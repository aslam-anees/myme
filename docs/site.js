const hero = document.querySelector('.hero')
const sky = hero.querySelector('.sky')
const title = hero.querySelector('.hero-title')
const copy = hero.querySelector('.hero-copy')
const device = hero.querySelector('.held-device')
const hand = hero.querySelector('.grip-hand')
const shell = hero.querySelector('.product-shell')
const grip = hero.querySelector('.grip-photo')
const activation = hero.querySelector('.activation')
const homeButton = hero.querySelector('.hero-home')
const staticHero = matchMedia('(prefers-reduced-motion: reduce), (max-height: 550px) and (orientation: landscape)')
let frame = 0
let range = 1
let stickyTop = 0
let startY = 0
let gripY = 0
let gripTravel = 0
let progress = 0
let pressing = false
let pendingPress = false
let didScrollPress = false
let idleTimer
let heroVisible = false

function scheduleIdleBlink() {
  clearTimeout(idleTimer)
  if (!heroVisible || document.hidden || staticHero.matches || pressing || pendingPress) return
  idleTimer = setTimeout(() => {
    device.classList.add('is-blinking')
    setTimeout(() => device.classList.remove('is-blinking'), 200)
    scheduleIdleBlink()
  }, 3000 + Math.random() * 3000)
}

function pressHome() {
  if (pressing) return
  pendingPress = false
  pressing = true
  clearTimeout(idleTimer)
  device.classList.remove('is-blinking')
  hero.classList.add('is-pressing')
  setTimeout(() => device.setAttribute('data-awake', 'true'), 135)
  setTimeout(() => {
    hero.classList.remove('is-pressing')
    pressing = false
    scheduleIdleBlink()
  }, 460)
}

homeButton.addEventListener('click', () => {
  if (pressing || pendingPress) return
  if (staticHero.matches || progress >= .62) {
    didScrollPress = true
    pressHome()
    return
  }
  pendingPress = true
  clearTimeout(idleTimer)
  const top = scrollY + hero.getBoundingClientRect().top - stickyTop
  scrollTo({ top: top + range * .69, behavior: 'smooth' })
  setTimeout(() => {
    if (!pendingPress) return
    pendingPress = false
    scheduleIdleBlink()
  }, 1200)
})

new IntersectionObserver(([entry]) => {
  heroVisible = entry.isIntersecting
  scheduleIdleBlink()
}, { threshold: .45 }).observe(sky)
document.addEventListener('visibilitychange', scheduleIdleBlink)
staticHero.addEventListener('change', scheduleIdleBlink)

function smoothstep(value) {
  const t = Math.max(0, Math.min(1, value))
  return t * t * (3 - 2 * t)
}

function render(time) {
  frame = 0
  if (staticHero.matches) return
  const scrolled = stickyTop - hero.getBoundingClientRect().top
  progress = Math.max(0, Math.min(1, scrolled / range))
  const descend = smoothstep((progress - .18) / .42)
  const reach = smoothstep((progress - .05) / .40)
  const contact = smoothstep((progress - .46) / .15)
  const rotation = -8 * (1 - descend)
  const bob = Math.sin(time / 820) * 4 * (1 - descend)
  const deviceY = startY + (gripY - startY) * descend + bob
  const handY = gripY + gripTravel * (1 - reach)

  title.style.opacity = 1 - smoothstep(progress / .43)
  copy.style.opacity = 1 - smoothstep(progress / .21)
  copy.inert = progress > .20
  device.style.transform = `translate3d(-48%, ${deviceY}px, 0) rotate(${rotation}deg)`
  shell.style.opacity = contact === 1 ? 0 : 1
  hand.style.opacity = 1 - contact
  grip.style.opacity = contact
  hand.style.transform = `translate3d(-48%, ${handY}px, 0)`
  activation.style.opacity = smoothstep((progress - .48) / .13) * (1 - smoothstep((progress - .9) / .10))

  if (progress < .50) didScrollPress = false
  if (progress >= .62 && progress < .98 && (!didScrollPress || pendingPress)) {
    didScrollPress = true
    pressHome()
  }
  if (progress < .34 && !document.hidden) schedule()
}

function schedule() {
  if (!frame && !staticHero.matches) frame = requestAnimationFrame(render)
}

function resize() {
  document.documentElement.classList.toggle('has-motion', !staticHero.matches)
  const size = device.offsetWidth
  startY = sky.offsetHeight * .50 - size * .41
  gripY = sky.offsetHeight - size + 12
  gripTravel = size + 12
  if (staticHero.matches) {
    for (const element of [title, copy, device, hand, shell, grip, activation]) element.removeAttribute('style')
    copy.inert = false
  }
  stickyTop = parseFloat(getComputedStyle(sky).top) || 0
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
const microphone = featureDemo.querySelector('[name="microphone"]')
const privacyStatus = offline.closest('.demo-panel').querySelector('.demo-status')
const voiceStatus = featureDemo.querySelector('.demo-status')

function updateDemo() {
  offline.checked = !publicSearch.checked
  privacyStatus.textContent = publicSearch.checked ? '● Web enabled' : '● On-device'
  voiceStatus.textContent = microphone.checked ? '● Listening' : '● Paused'
  featureDemo.classList.toggle('mic-paused', !microphone.checked)
  syncWaveform()
}

offline.addEventListener('change', () => {
  publicSearch.checked = !offline.checked
  updateDemo()
})
publicSearch.addEventListener('change', updateDemo)
microphone.addEventListener('change', updateDemo)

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
let waveformVisible = false
let seconds = 0
let playback

function syncWaveform() {
  const active = waveformVisible && seconds < 5 && microphone.checked && !motionPreference.matches
  featureDemo.classList.toggle('is-playing', active)
  clearInterval(playback)
  if (!active) return
  playback = setInterval(() => {
    seconds += 1
    timer.textContent = `0:0${seconds}`
    if (seconds === 5) syncWaveform()
  }, 1000)
}

updateDemo()
motionPreference.addEventListener('change', syncWaveform)
new IntersectionObserver(([entry]) => {
  waveformVisible = entry.intersectionRatio >= .5
  syncWaveform()
}, { threshold: .5 }).observe(waveform)
