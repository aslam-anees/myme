const hero = document.querySelector('.hero')
const sky = hero.querySelector('.sky')
const title = hero.querySelector('.hero-title')
const copy = hero.querySelector('.hero-copy')
const floating = hero.querySelector('.floating-device')
const held = hero.querySelector('.held-device')
const glow = hero.querySelector('.activation-glow')
const activation = hero.querySelector('.activation')
const staticHero = matchMedia('(prefers-reduced-motion: reduce), (max-height: 550px) and (orientation: landscape)')
let frame = 0
let range = 1
let stickyTop = 0
let handOffset = 0

function smoothstep(value) {
  const t = Math.max(0, Math.min(1, value))
  return t * t * (3 - 2 * t)
}

function render(time) {
  frame = 0
  if (staticHero.matches) return

  const scrolled = stickyTop - hero.getBoundingClientRect().top
  const progress = Math.max(0, Math.min(1, scrolled / range))
  const settle = smoothstep(progress / .33)
  const catchDevice = smoothstep((progress - .12) / .42)
  const handoff = smoothstep((progress - .27) / .22)
  const lowerHand = smoothstep((progress - .40) / .24)
  const press = smoothstep((progress - .58) / .10) - smoothstep((progress - .71) / .12)
  const bob = Math.sin(time / 820) * 5 * (1 - settle)

  title.style.opacity = 1 - smoothstep(progress / .43)
  copy.style.opacity = 1 - smoothstep(progress / .21)
  copy.inert = progress > .20
  floating.style.opacity = 1 - handoff
  floating.style.transform = `translate(-50%, calc(-50% + ${bob}px)) rotate(${-10 * (1 - settle)}deg)`
  held.style.opacity = handoff
  held.style.transform = `translate(-48%, calc(${-41 + 21 * (1 - catchDevice)}% + ${handOffset * lowerHand}px)) scale(${1 - .012 * press})`
  glow.style.opacity = .7 * press
  activation.style.opacity = smoothstep((progress - .48) / .13) * (1 - smoothstep((progress - .9) / .10))

  if (progress < .34 && !document.hidden) schedule()
}

function schedule() {
  if (!frame && !staticHero.matches) frame = requestAnimationFrame(render)
}

function resize() {
  document.documentElement.classList.toggle('has-motion', !staticHero.matches)
  if (staticHero.matches) {
    for (const element of [title, copy, floating, held, glow, activation]) {
      element.removeAttribute('style')
    }
    copy.inert = false
  }
  stickyTop = parseFloat(getComputedStyle(sky).top) || 0
  handOffset = Math.max(0, sky.offsetHeight - held.offsetTop - held.offsetWidth * .59 + 12)
  range = Math.max(1, hero.offsetHeight - sky.offsetHeight)
  schedule()
}

addEventListener('scroll', schedule, { passive: true })
addEventListener('resize', resize)
document.addEventListener('visibilitychange', schedule)
staticHero.addEventListener('change', resize)
resize()

const featureSection = document.querySelector('.why-myme')
const featureMotion = featureSection.querySelector('.feature-motion')
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)')
let userPlayback

function updateFeaturePlayback() {
  const playing = userPlayback ?? !reduceMotion.matches
  featureSection.classList.toggle('is-playing', playing)
  featureMotion.textContent = playing ? 'Pause animation' : 'Play animation'
}

featureMotion.addEventListener('click', () => {
  userPlayback = !featureSection.classList.contains('is-playing')
  updateFeaturePlayback()
})
reduceMotion.addEventListener('change', updateFeaturePlayback)
updateFeaturePlayback()
featureMotion.hidden = false
