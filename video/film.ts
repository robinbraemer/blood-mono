// Renders media/blood-mono.mp4, .gif and .png with Chrome and ffmpeg: bun video/film.ts
// video/film.html draws any moment of the film, so every frame is exact, however long it takes.
import { $ } from "bun"
import { mkdir } from "node:fs/promises"
import { join } from "node:path"

const FPS = 30, STILL = 12.9
const BAR = 87 // what Chrome takes from the height of its window
const root = join(import.meta.dir, ".."), frames = join(root, "build/frames"), media = join(root, "media")
const chrome = process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

await $`rm -rf ${frames}`
await mkdir(frames, { recursive: true })

const view = new Bun.WebView({ width: 1920, height: 1080 + BAR, backend: { type: "chrome", path: chrome } })
await view.navigate(`file://${root}/video/film.html`)
await view.evaluate("document.fonts.load('40px BM').then(() => true)")
const code = (await Bun.file(join(import.meta.dir, "code.blood")).text()).trimEnd()
const seconds = await view.evaluate(`setup(${JSON.stringify(code)})`) as number
for (let frame = 0; frame < seconds * FPS; frame++) {
  await view.evaluate(`(render(${frame / FPS}), new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true)))))`)
  await Bun.write(join(frames, `${String(frame).padStart(4, "0")}.png`), await view.screenshot())
}
view.close()

const mp4 = join(media, "blood-mono.mp4")
await $`ffmpeg -v error -y -framerate ${FPS} -i ${frames}/%04d.png -vf crop=1920:1080:0:0 -c:v libx264 -preset slow -crf 16 -pix_fmt yuv420p -movflags +faststart ${mp4}`
await $`ffmpeg -v error -y -ss ${STILL} -i ${mp4} -frames:v 1 ${media}/blood-mono.png`
await $`ffmpeg -v error -y -ss 1.5 -i ${mp4} -vf ${"fps=20,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64[p];[b][p]paletteuse=dither=none"} ${media}/blood-mono.gif`
