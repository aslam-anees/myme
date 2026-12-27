const get = selector => document.querySelector(selector)
const home = get('#home'), sky = get('.sky'), title = get('h1')
const device = get('.device'), hands = document.querySelectorAll('.hand')
const intro = get('.intro'), caption = get('.caption'), eyes = get('.eyes'), stars = get('.stars')
const reduced = matchMedia('(prefers-reduced-motion: reduce)')
let frame, range
function ease(x) {
  x = Math.max(0, Math.min(1, x))
  return x*x*(3-2*x)
}
function draw(time) {
  frame = 0
  const p = reduced.matches ? 0 : scrollY / range
  const catchUp = ease((p-.04)/.39), press = ease((p-.48)/.14)-ease((p-.72)/.1)
  const awake = ease((p-.58)/.1)
  const bob = reduced.matches ? 0 : Math.sin(time/900)*6*(1-catchUp)
  title.style.opacity = 1-ease(p/.34)
  intro.style.opacity = 1-ease(p/.12)
  intro.style.pointerEvents = p > .12 ? 'none' : ''
  device.style.transform = `translateY(${bob}px) rotate(${-9*(1-catchUp)}deg) scale(${1-.012*press})`
  hands.forEach(hand => {
    hand.style.transform = `translate(${-2.7*press}%,${110*(1-catchUp)}%)`
  })
  caption.style.opacity = ease((p-.37)/.1)-ease((p-.72)/.14)
  stars.style.opacity = 1-awake
  eyes.style.opacity = awake
  eyes.style.transform = `scaleY(${.08+.92*awake})`
  sky.style.opacity = 1-ease((p-.82)/.18)
  if (!reduced.matches && p < .43 && !document.hidden) schedule()
}
function schedule() {
  if (!frame) frame = requestAnimationFrame(draw)
}
function resize() {
  range = Math.max(1, home.offsetHeight-sky.offsetHeight)
  schedule()
}
addEventListener('scroll', schedule, {passive:true})
addEventListener('resize', resize)
document.addEventListener('visibilitychange', schedule)
reduced.addEventListener('change', resize)
resize()
