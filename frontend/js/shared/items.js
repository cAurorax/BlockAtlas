// Static interface assets only. Never interpolate resource or player input as a path.
const items = {
  feed: 'compass_16', library: 'block/bookshelf', bench:'block/crafting_table_front', book:'book', ai: 'enchanted_book',
  launch: 'firework_rocket', friends: 'totem_of_undying', coop: 'ender_pearl',
  mine: 'writable_book', settings: 'redstone',
  saved: 'bundle', filled: 'bundle_filled', draft: 'writable_book',
  vision: 'spyglass', mod: 'diamond_pickaxe', shaders: 'amethyst_shard',
  notice: 'bell', day: 'clock_00', night: 'clock_32',
  video: 'music_disc_cat', shot: 'painting', all: 'map', top: 'nether_star',
  chat: 'paper', health: 'golden_apple', tags: 'name_tag', edit: 'feather',
  java: 'experience_bottle', memory: 'redstone', files: 'map',
  profile: 'name_tag', art: 'brush', lock: 'iron_ingot', screen: 'item_frame',
  help: 'knowledge_book', fire: 'blaze_powder', lamp: 'lantern', upload: 'arrow',
  console: 'block/furnace_front_on', star: 'nether_star',
  sound: 'goat_horn', camera: 'spyglass', link: 'lead', signal: 'ender_eye',
  backup: 'block/obsidian', pin:'name_tag',
};
const base='/static/vanilla/';

export function item(key, size=20) {
  if(key==='worlds')return `<span class="mc-item mc-worlds" aria-hidden="true" style="--item:${size}px"></span>`;
  const file=items[key] || items.library;
  return `<img class="mc-item mc-${key}" aria-hidden="true" alt="" style="--item:${size}px" draggable="false" width="${size}" height="${size}" src="${base}${file.includes('/')?'':'item/'}${file}.png">`;
}

const frames=Array.from({length:32},(_,i)=>base+'item/compass_'+String((16+i)%32).padStart(2,'0')+'.png');
const duration=480;
const poses={
  feed:['rotate(0deg)','translateX(-2px) rotate(-11deg)','translateX(2px) rotate(9deg)','rotate(-5deg)','rotate(2deg)','rotate(0deg)'],
  friends:['rotate(0deg)','rotate(360deg)'],
  launch:['none','translate(-3px,3px)','translate(5px,-7px)','translate(-2px,1px)','none'],
  ai:['none','rotate(-12deg)','rotate(12deg) scale(1.18)','rotate(-6deg)','none'],
  coop:['none','scale(.6)','scale(1.25)','scale(.9)','none'],
  library:['none','rotate(12deg)','rotate(-13deg)','rotate(6deg)','none'],
};
const bounce=['none','translateY(2px)','translateY(-5px)','translateY(1px)','none'];
const reduced=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
let sprites;
export function preloadCompass(){
  if(reduced())return;
  sprites??=frames.map(src=>{
    const image=new Image();
    image.src=src;
    return image;
  });
}

export function playItem(key) {
  if(reduced())return;
  const icon=document.querySelector('#rail-nav [aria-current="page"] .item-slot .mc-item');
  if(!icon)return;
  icon.motion?.cancel();
  const motion=icon.motion=icon.animate({transform:poses[key]||bounce},{duration,easing:'ease-out'});
  if(key!=='feed')return;
  // Use the shake's clock for the needle too, including after repeated clicks.
  preloadCompass();
  let last=-1;
  function step(){
    if(!icon.isConnected||icon.motion!==motion)return;
    const t=Math.min(1,(motion.currentTime||0)/duration);
    const index=Math.floor(32*(1-(1-t)**1.35))%32;
    if(last!==index)icon.src=frames[index];
    last=index;
    if(t<1)requestAnimationFrame(step);
  }
  step();
}
