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

const featureDemo = document.querySelector('.why-myme')
const searchInput = featureDemo.querySelector('.demo-search input')
const searchResult = featureDemo.querySelector('.demo-result')
const memories = [
  { words: 'spare keys kitchen drawer', reply: 'You left them in the kitchen drawer.' },
  { words: 'shopping list apples oats', reply: 'You added apples and oats to your shopping list.' },
  { words: 'reminder water plants evening', reply: 'You set a reminder to water the plants this evening.' },
]

function searchMemories() {
  const terms = searchInput.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const match = terms.length && memories.find(memory => terms.every(term => memory.words.includes(term)))
  searchResult.querySelector('strong').textContent = match ? '● Related memory found' : 'Conversation history'
  searchResult.querySelector('p').textContent = match ? `“${match.reply}”` : terms.length ? 'No matching sample conversations.' : 'Type a word to search sample conversations.'
  searchResult.querySelector('small').textContent = match ? 'Previous conversation' : ''
}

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
const playButton = featureDemo.querySelector('.feature-motion')
const motionPreference = matchMedia('(prefers-reduced-motion: reduce)')
const timer = featureDemo.querySelector('.demo-time')
let tick = 0
let playback
let userPlayback

function setPlayback() {
  const playing = userPlayback ?? !motionPreference.matches
  featureDemo.classList.toggle('is-playing', playing)
  playButton.textContent = playing ? 'Pause animation' : 'Play animation'
  clearInterval(playback)
  if (playing) {
    playback = setInterval(() => {
      tick = (tick + 1) % 6
      timer.textContent = `0:0${tick}`
    }, 1000)
  }
}

playButton.addEventListener('click', () => {
  userPlayback = !featureDemo.classList.contains('is-playing')
  setPlayback()
})
motionPreference.addEventListener('change', setPlayback)
setPlayback()
playButton.hidden = false
