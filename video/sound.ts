// The sound of the film, made of sine waves and noise: a drone, a heart, the keys, and every drop when it lands.

const RATE = 48000

export interface Key { at: number; key: string }
export interface Landing { at: number; pan: number; loud: number } // seconds, -1 left to 1 right, 0 to 1
/**
 * In seconds from the first key: when it starts to bleed, the camera is close, the drop tears off and lands, and the film
 * cuts to the headline. The film loops, and the file starts with the last seconds, the `opening`.
 */
export interface Score { seconds: number; opening: number; bleeds: number; close: number; tears: number; lands: number; cut: number; keys: Key[]; landings: Landing[] }

const TAIL = 2.5 // what still sounds after the end is heard at the start

let seed = 7
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
const noise = () => random() * 2 - 1
const between = (a: number, b: number) => a + (b - a) * random()
const ramp = (x: number, from: number, to: number) => { const k = Math.max(0, Math.min(1, (x - from) / (to - from))); return k * k * (3 - 2 * k) }

class Track {
  readonly left: Float32Array
  readonly right: Float32Array
  constructor(seconds: number) {
    this.left = new Float32Array(Math.ceil(seconds * RATE))
    this.right = new Float32Array(this.left.length)
  }
  /** Adds a sound that starts at a time. It gets the seconds since then. */
  add(at: number, seconds: number, pan: number, wave: (t: number) => number) {
    const first = Math.round(at * RATE), l = Math.cos((pan + 1) * Math.PI / 4), r = Math.sin((pan + 1) * Math.PI / 4)
    for (let i = 0; i < seconds * RATE && first + i < this.left.length; i++) {
      const value = wave(i / RATE)
      this.left[first + i]! += value * l
      this.right[first + i]! += value * r
    }
  }
}

/** Keeps what is below a frequency. */
function low(frequency: number) {
  const k = 1 - Math.exp(-2 * Math.PI * frequency / RATE)
  let a = 0, b = 0
  return (x: number) => { a += k * (x - a); b += k * (a - b); return b }
}

/** A large, dark room: echoes that feed themselves and lose their highs, after Schroeder. */
function room(input: Float32Array, spread: number): Float32Array {
  const out = new Float32Array(input.length)
  for (const length of [1687, 1931, 2053, 2251, 2399, 2617]) {
    const line = new Float32Array(length + spread)
    let damped = 0
    for (let i = 0, n = 0; i < input.length; i++, n = (n + 1) % line.length) {
      const echo = line[n]!
      damped += 0.42 * (echo - damped)
      line[n] = input[i]! + damped * 0.93
      out[i]! += echo / 6
    }
  }
  for (const length of [556, 341]) {
    const line = new Float32Array(length + spread)
    for (let i = 0, n = 0; i < out.length; i++, n = (n + 1) % line.length) {
      const echo = line[n]!
      line[n] = out[i]! + echo * 0.5
      out[i] = echo - out[i]! * 0.5
    }
  }
  return out
}

/** A drop lands: a wet tap, and the bubble it pulls under. A bubble rings at 3.26 Hz m over its radius (Minnaert, 1933). */
function lands(track: Track, { at, pan, loud }: Landing) {
  const pitch = 3.26 / between(0.0029, 0.0048), late = between(0.012, 0.022), wet = low(2600)
  track.add(at, 0.35, pan, (t) => {
    const tap = wet(noise()) * Math.exp(-t / 0.006) * 1.1 + Math.sin(2 * Math.PI * (150 * t - 160 * t * t)) * Math.exp(-t / 0.028) * 0.55
    const b = t - late
    const bubble = b < 0 ? 0 : Math.sin(2 * Math.PI * pitch * (b + 3.2 * b * b)) * Math.exp(-b / 0.042) * (1 - Math.exp(-b / 0.002)) * 0.8
    return loud * (tap + bubble)
  })
}

/** The drop that the camera follows. Time is stretched, so its sound is too: lower, longer, and it fills the room. */
function impact(dry: Track, wet: Track, at: number) {
  const splat = low(1500), body = (t: number) => Math.sin(2 * Math.PI * (46 * t + 3.4 * (1 - Math.exp(-t / 0.05)))) * Math.exp(-t / 0.45)
  const bubble = (t: number, late: number, pitch: number, long: number) => t < late ? 0 : Math.sin(2 * Math.PI * pitch * ((t - late) + 0.9 * (t - late) ** 2)) * Math.exp(-(t - late) / long) * (1 - Math.exp(-(t - late) / 0.004))
  const wave = (t: number) => body(t) + splat(noise()) * Math.exp(-t / 0.022) * 1.5 + bubble(t, 0.05, 392, 0.16) * 0.55 + bubble(t, 0.17, 523, 0.11) * 0.28
  dry.add(at, 2, 0, (t) => 0.62 * wave(t))
  wet.add(at, 2, 0, (t) => 0.42 * wave(t))
}

/** The neck breaks: something wet lets go. */
function tear(dry: Track, wet: Track, at: number) {
  const wave = (t: number) => Math.sin(2 * Math.PI * (240 * t + 700 * t * t)) * Math.exp(-t / 0.05) * (1 - Math.exp(-t / 0.004))
  dry.add(at, 0.4, 0, (t) => 0.2 * wave(t))
  wet.add(at, 0.4, 0, (t) => 0.3 * wave(t))
}

/**
 * A key of a mechanical keyboard. The switch clicks, the key hits the plate, and the case rings in a few tones that die
 * within a blink. On the way up it is quieter and higher. A key always sounds the same, and comes from where it is.
 */
function press(dry: Track, wet: Track, at: number, key: string) {
  const rows = ["1234567890-=", "qwertyuiop[]", "asdfghjkl;'", "zxcvbnm,./"], row = rows.findIndex((r) => r.includes(key.toLowerCase()))
  const enter = key === "\n", space = key === " ", column = row < 0 ? 9 : rows[row]!.indexOf(key.toLowerCase())
  const pan = enter ? 0.45 : space ? 0 : (column - 4.5) / 12
  const size = enter ? 0.72 : space ? 0.62 : 1 + 0.035 * ((key.charCodeAt(0) * 7) % 5 - 2) - 0.03 * row // large keys are deeper
  const loud = (enter ? 1.25 : space ? 1.05 : 1) * between(0.88, 1.06)
  const hit = (pitch: number, long: number) => {
    const click = low(5200), body = low(900)
    return (t: number) => {
      let y = Math.sin(2 * Math.PI * 128 * pitch * t) * Math.exp(-t / (0.026 * long)) * 0.8
      for (const [tone, decay, k] of [[297, 0.021, 0.75], [563, 0.012, 0.42], [1130, 0.007, 0.24], [2370, 0.0036, 0.13]] as const) y += Math.sin(2 * Math.PI * tone * pitch * t) * Math.exp(-t / (decay * long)) * k
      const grit = noise()
      return (y + click(grit) * Math.exp(-t / 0.0016) * 0.9 + body(grit) * Math.exp(-t / 0.009) * 0.9) * Math.min(1, t / 0.0004)
    }
  }
  const down = hit(size, enter || space ? 1.35 : 1), up = hit(size * 1.42, 0.6), late = between(0.05, 0.062)
  dry.add(at, 0.2, pan, (t) => 0.55 * loud * down(t))
  wet.add(at, 0.2, pan, (() => { const again = hit(size, 1); return (t: number) => 0.035 * loud * again(t) })())
  dry.add(at + late, 0.12, pan, (t) => 0.15 * loud * up(t))
}

function heart(track: Track, at: number, loud: number) {
  for (const [late, pitch, k] of [[0, 52, 1], [0.24, 61, 0.7]] as const) {
    const muffled = low(300)
    track.add(at + late, 0.4, 0, (t) => loud * k * (Math.sin(2 * Math.PI * (pitch * t + 1.6 * (1 - Math.exp(-t / 0.03)))) * Math.exp(-t / 0.085) + muffled(noise()) * Math.exp(-t / 0.03) * 0.6))
  }
}

export function sound({ seconds, opening, bleeds, close, tears, lands: hits, cut, keys, landings }: Score): Uint8Array {
  const all = seconds + TAIL, dry = new Track(all), wet = new Track(all)

  // two low strings a hair apart, and a minor second that creeps in when it starts to bleed
  for (const side of [-1, 1]) {
    const dark = low(700), wind = low(700), deep = low(160)
    dry.add(0, all, side * 0.7, (t) => {
      const string = (pitch: number) => { let y = 0; for (let n = 1; n < 9; n++) y += Math.sin(2 * Math.PI * pitch * n * t + n * side) / n; return y }
      const breath = 0.75 + 0.25 * Math.sin(2 * Math.PI * t / 5.3 + side)
      const tension = ramp(t, bleeds, hits) * (t < cut ? 1 : 0.55)
      const held = t < hits ? 1 - ramp(t, hits - 0.3, hits - 0.03) : t < cut ? 0.3 * ramp(t, hits + 0.6, cut) : 0.3 + 0.7 * ramp(t, cut, cut + 0.4) // silence before the drop lands
      const hiss = noise(), air = wind(hiss) - deep(hiss)
      return held * ramp(t, 0, 1.5) * (0.5 + 0.5 * ramp(t, bleeds - 0.3, bleeds + 1)) * (1 - ramp(t, seconds, seconds + 1.5)) * (
        dark(string(36.71 + side * 0.09) * 0.055 + string(73.42 - side * 0.13) * 0.08 + string(77.78 + side * 0.11) * 0.075 * tension) * breath * (0.7 + 0.5 * tension)
        + air * 0.16 * (0.5 + 0.5 * Math.sin(2 * Math.PI * t / 7.1 - 1.2 * side)))
    })
    // far away, something high that does not fit
    for (const [pitch, k] of [[587.3, 0.5], [622.3, 0.5], [1174.7, 0.35], [1244.5, 0.4]] as const) {
      wet.add(bleeds, all - bleeds, side * 0.9, (t) => {
        const at = t + bleeds, swell = at < cut ? 1.3 * ramp(at, bleeds, hits) ** 2 * (1 - ramp(at, hits - 0.2, hits - 0.02)) : 0.32 * ramp(at, cut + 0.6, cut + 3) * (1 - ramp(at, seconds, seconds + 0.5))
        return 0.014 * k * swell * Math.sin(2 * Math.PI * pitch * (t + side * 0.0004 * Math.sin(2 * Math.PI * 4.7 * t)))
      })
    }
  }

  for (const { at, key } of keys) press(dry, wet, at, key)

  // the camera rushes in, and air passes while the drop falls
  for (const [from, to, loud] of [[close - 2.7, close - 0.2, 0.5], [tears + 0.2, hits, 0.6]] as const) {
    for (const side of [-1, 1]) {
      const upper = low(520), lower = low(170)
      dry.add(from, to - from, side * 0.8, (t) => { const x = noise(), k = t / (to - from); return loud * (upper(x) - lower(x)) * ramp(k, 0, 0.8) * (1 - ramp(k, 0.86, 1)) })
    }
  }

  for (let at = bleeds + 0.3, gap = 0.95; at < close - 0.4; at += gap, gap *= 0.93) heart(dry, at, 0.42)
  for (const at of [close + 0.35, hits + 1.05]) heart(dry, at, 0.4) // time nearly stands still
  tear(dry, wet, tears)
  impact(dry, wet, hits)
  for (let at = cut + 1.15; at < seconds - 0.4; at += 1.15) heart(dry, at, 0.3)

  const rumble = low(110)
  for (const [track, loud] of [[dry, 0.75], [wet, 0.22]] as const) {
    track.add(cut, 2.6, 0, (t) => loud * (Math.sin(2 * Math.PI * (34 * t + 3.2 * (1 - Math.exp(-t / 0.06)))) * Math.exp(-t / 0.7) + rumble(noise()) * Math.exp(-t / 0.4) * 1.5) * Math.min(1, t / 0.003))
  }

  for (const landing of landings) {
    const same = seed
    lands(dry, { ...landing, loud: landing.loud * 0.5 })
    seed = same
    lands(wet, { ...landing, loud: landing.loud * 0.2 })
  }

  const channels = [[dry.left, room(wet.left, 0)], [dry.right, room(wet.right, 23)]].map(([a, b]) => {
    const length = Math.round(seconds * RATE), first = length - Math.round(opening * RATE), mixed = new Float32Array(length)
    a!.forEach((x, i) => { mixed[(i - first + 2 * length) % length]! += x + b![i]! })
    return mixed.map((x) => Math.tanh(1.25 * x))
  })
  const peak = channels.reduce((most, c) => c.reduce((m, x) => Math.max(m, Math.abs(x)), most), 0)
  const samples = new Int16Array(channels[0]!.length * 2)
  channels.forEach((c, side) => c.forEach((x, i) => { samples[2 * i + side] = Math.round(x / peak * 0.84 * 32767) }))
  return wav(samples)
}

function wav(samples: Int16Array): Uint8Array {
  const file = new Uint8Array(44 + samples.byteLength), view = new DataView(file.buffer)
  const text = (at: number, value: string) => file.set(new TextEncoder().encode(value), at)
  text(0, "RIFF"); view.setUint32(4, 36 + samples.byteLength, true); text(8, "WAVEfmt ")
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 2, true)
  view.setUint32(24, RATE, true); view.setUint32(28, RATE * 4, true); view.setUint16(32, 4, true); view.setUint16(34, 16, true)
  text(36, "data"); view.setUint32(40, samples.byteLength, true)
  file.set(new Uint8Array(samples.buffer), 44)
  return file
}
