const hero = document.querySelector('.hero')
const sky = hero.querySelector('.sky')
const title = hero.querySelector('.hero-title')
const copy = hero.querySelector('.hero-copy')
const floating = hero.querySelector('.floating-device')
const held = hero.querySelector('.held-device')
const activation = hero.querySelector('.activation')
const staticHero = matchMedia('(prefers-reduced-motion: reduce), (max-height: 550px) and (orientation: landscape)')
let frame = 0
let range = 1
let stickyTop = 0
let handOffset = 0
let didScrollPress = false
const floatingHome = floating.querySelector('.hero-home')
const heldHome = held.querySelector('.hero-home')

const reduceHeroMotion = matchMedia('(prefers-reduced-motion: reduce)')
let pressing = false
let pendingPress = false
let idleTimer
let activeDevice = floating
let heroVisible = false

function scheduleIdleBlink() {
  clearTimeout(idleTimer)
  if (!heroVisible || document.hidden || reduceHeroMotion.matches || pressing || pendingPress) return
  idleTimer = setTimeout(() => {
    const device = activeDevice
    device.classList.add('is-blinking')
    setTimeout(() => device.classList.remove('is-blinking'), 200)
    scheduleIdleBlink()
  }, 3000 + Math.random() * 3000)
}

function pressHome(device) {
  if (pressing) return
  pendingPress = false
  pressing = true
  clearTimeout(idleTimer)
  device.classList.remove('is-blinking')
  device.classList.add('is-pressing')
  setTimeout(() => device.setAttribute('data-awake', 'true'), 135)
  setTimeout(() => {
    device.classList.remove('is-pressing')
    pressing = false
    scheduleIdleBlink()
  }, 460)
}

floatingHome.addEventListener('click', () => {
  if (pressing || pendingPress) return
  if (staticHero.matches) {
    pressHome(floating)
    return
  }
  pendingPress = true
  didScrollPress = false
  clearTimeout(idleTimer)
  const top = scrollY + hero.getBoundingClientRect().top - stickyTop
  scrollTo({ top: top + range * .69, behavior: 'smooth' })
  // Recover if the user interrupts the smooth scroll before the hand settles.
  setTimeout(() => {
    if (!pendingPress) return
    pressHome(activeDevice)
  }, 1200)
})
heldHome.addEventListener('click', () => pressHome(held))

new IntersectionObserver(([entry]) => {
  heroVisible = entry.isIntersecting
  scheduleIdleBlink()
}, { threshold: .45 }).observe(sky)
document.addEventListener('visibilitychange', scheduleIdleBlink)
reduceHeroMotion.addEventListener('change', scheduleIdleBlink)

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
  floatingHome.disabled = handoff >= .5
  heldHome.disabled = handoff < .5
  activeDevice = heldHome.disabled ? floating : held
  if (progress < .52) didScrollPress = false
  if (progress >= .65 && progress < .95 && !didScrollPress) {
    didScrollPress = true
    pressHome(held)
  }
  const bob = Math.sin(time / 820) * 5 * (1 - settle)

  title.style.opacity = 1 - smoothstep(progress / .43)
  copy.style.opacity = 1 - smoothstep(progress / .21)
  copy.inert = progress > .20
  floating.style.opacity = 1 - handoff
  floating.style.transform = `translate(-50%, calc(-50% + ${bob}px)) rotate(${-10 * (1 - settle)}deg)`
  held.style.opacity = handoff
  held.style.transform = `translate(-48%, calc(${-41 + 21 * (1 - catchDevice)}% + ${handOffset * lowerHand}px))`
  activation.style.opacity = smoothstep((progress - .48) / .13) * (1 - smoothstep((progress - .9) / .10))

  if (progress < .34 && !document.hidden) schedule()
}

function schedule() {
  if (!frame && !staticHero.matches) frame = requestAnimationFrame(render)
}

function resize() {
  document.documentElement.classList.toggle('has-motion', !staticHero.matches)
  if (staticHero.matches) {
    for (const element of [title, copy, floating, held, activation]) {
      element.removeAttribute('style')
    }
    copy.inert = false
    floatingHome.disabled = false
    heldHome.disabled = true
    activeDevice = floating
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

const featureDemo = document.querySelector('.why-myme')
const searchInput = featureDemo.querySelector('.demo-search input')
const searchResult = featureDemo.querySelector('.demo-result')
function searchMemories() {
  const hasQuery = searchInput.value.trim() !== ''
  searchResult.querySelector('strong').textContent = hasQuery ? '● Related memory found' : 'Conversation history'
  searchResult.querySelector('p').textContent = hasQuery ? '“It’s on the dining table.”' : 'Type a word to search conversations.'
  searchResult.querySelector('small').textContent = hasQuery ? 'Previous conversation' : ''
}

searchMemories()
searchInput.addEventListener('input', searchMemories)
featureDemo.querySelector('.demo-search button').addEventListener('click', () => {
  searchInput.value = ''
  searchMemories()
  searchInput.focus()
})

const offline = featureDemo.querySelector('[name="offline"]')
const publicSearch = featureDemo.querySelector('[name="public-search"]')
offline.addEventListener('change', () => {
  if (offline.checked) publicSearch.checked = false
})
publicSearch.addEventListener('change', () => {
  if (publicSearch.checked) offline.checked = false
})

const wave = featureDemo.querySelector('.demo-wave')
const heights = [8, 13, 19, 25, 21, 35, 52, 63, 59, 43, 56, 83, 94, 71, 87, 100, 89, 63, 56, 80, 84, 62, 48, 38, 44, 32, 21, 16, 12, 9]
heights.forEach((height, index) => {
  const bar = document.createElement('i')
  bar.style.setProperty('--height', `${height}%`)
  bar.style.setProperty('--opacity', Math.min(1, .18 + height / 95))
  bar.style.setProperty('--delay', `-${index * .11}s`)
  wave.append(bar)
})
const waveform = featureDemo.querySelector('.demo-audio')
const timer = featureDemo.querySelector('.demo-time')
const motionPreference = matchMedia('(prefers-reduced-motion: reduce)')
let waveformPlayed = false

const waveformObserver = new IntersectionObserver(([entry]) => {
  if (!entry.isIntersecting || waveformPlayed || motionPreference.matches) return
  waveformPlayed = true
  featureDemo.classList.add('is-playing')
  let seconds = 0
  const playback = setInterval(() => {
    seconds += 1
    timer.textContent = `0:0${seconds}`
    if (seconds === 5 || motionPreference.matches) {
      clearInterval(playback)
      featureDemo.classList.remove('is-playing')
    }
  }, 1000)
}, { threshold: .5 })
waveformObserver.observe(waveform)
