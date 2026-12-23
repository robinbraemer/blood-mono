// Renders everything in media/ with uv, Chrome and ffmpeg: bun video/film.ts
// film.html draws any moment of the film, so every frame is exact, however long it takes. drops.py asks the font when
// drops land, and sound.ts lets them be heard. `bun video/film.ts sound` only renews the sound.
import { $ } from "bun"
import { mkdir } from "node:fs/promises"
import { join } from "node:path"
import { type Score, sound } from "./sound"

const FPS = 60, STILL = 14.9, SPLIT = 4 // browsers that draw at the same time
const BAR = 87 // what Chrome takes from the height of its window
const root = join(import.meta.dir, ".."), frames = join(root, "build/frames"), media = join(root, "media")
const chrome = process.env.CHROME ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

const drops = await $`uv run ${join(import.meta.dir, "drops.py")}`.json()

async function open() {
  const view = new Bun.WebView({ width: 1920, height: 1080 + BAR, backend: { type: "chrome", path: chrome } })
  await view.navigate(`file://${root}/video/film.html`)
  await view.evaluate("document.fonts.load('40px BM').then(() => true)")
  const code = (await Bun.file(join(import.meta.dir, "code.blood")).text()).trimEnd()
  return { view, ...await view.evaluate(`setup(${JSON.stringify(code)}, ${JSON.stringify(drops)})`) as { seconds: number; lands: number } }
}

async function draw(part: number) {
  const { view, seconds } = await open()
  for (let frame = part; frame < seconds * FPS; frame += SPLIT) {
    await view.evaluate(`(render(${frame / FPS}), new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true)))))`)
    await Bun.write(join(frames, `${String(frame).padStart(4, "0")}.png`), await view.screenshot())
  }
  view.close()
}

const { view, lands } = await open()
const score = await view.evaluate(`score()`) as Score
for (const [light, file] of [[false, "code-dark"], [true, "code-light"]] as const) {
  await view.evaluate(`(still(${light}), new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true)))))`)
  await Bun.write(join(root, "build/still.png"), await view.screenshot())
  await $`ffmpeg -v error -y -i ${join(root, "build/still.png")} -vf crop=1900:760:0:0 ${join(media, `${file}.png`)}`
}
view.close()
const wav = join(root, "build/sound.wav"), silent = join(root, "build/silent.mp4"), mp4 = join(media, "blood-mono.mp4")
await Bun.write(wav, sound(score))

if (process.argv[2] !== "sound") {
  await $`rm -rf ${frames}`
  await mkdir(frames, { recursive: true })
  await Promise.all(Array.from({ length: SPLIT }, (_, part) => draw(part)))
  await $`ffmpeg -v error -y -framerate ${FPS} -i ${frames}/%04d.png -vf crop=1920:1080:0:0 -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p ${silent}`
  await $`ffmpeg -v error -y -ss ${STILL} -i ${silent} -frames:v 1 ${media}/blood-mono.png`

  // the life of a drop, once as a row of pictures and once as a loop
  const tears = score.opening + score.tears
  const moments = [tears - 0.9, tears - 0.15, tears + 0.06, tears + 0.3, tears + 0.8, lands - 0.35, lands + 0.05, lands + 0.7]
  const row = moments.flatMap((t) => ["-i", join(frames, `${String(Math.round(t * FPS)).padStart(4, "0")}.png`)])
  await $`ffmpeg -v error -y ${row} -filter_complex ${`${moments.map((_, n) => `[${n}]crop=356:680:782:70,pad=360:680:2:0:color=0x2b2224[p${n}]`).join(";")};${moments.map((_, n) => `[p${n}]`).join("")}hstack=8,scale=1920:-1`} ${media}/drop.png`
  const gif = (width: number, fps: number) => `fps=${fps},scale=${width}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64[p];[b][p]paletteuse=dither=none`
  await $`ffmpeg -v error -y -ss ${score.opening + score.close - 1.6} -to ${lands + 1.1} -i ${silent} -vf ${gif(960, 25)} ${media}/drop.gif`
  await $`ffmpeg -v error -y -i ${silent} -vf ${gif(960, 20)} ${media}/blood-mono.gif`
}
await $`ffmpeg -v error -y -i ${silent} -i ${wav} -c:v copy -c:a aac -b:a 192k -movflags +faststart ${mp4}`
