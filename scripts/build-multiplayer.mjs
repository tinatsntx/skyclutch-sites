// Use the browser's exact simulation source. Never maintain a second ruleset.
import {readFileSync, writeFileSync, mkdirSync} from 'node:fs';
import assert from 'node:assert/strict';
const root = new URL('../', import.meta.url);
const html = readFileSync(new URL('game/index.html', root), 'utf8');
const between = (start, end) => {
  const a=html.indexOf(start), b=html.indexOf(end,a);
  assert.ok(a>=0 && b>a, `Engine boundary missing: ${start}`);
  return html.slice(a,b);
};
const engine=between('const TAU=Math.PI*2;', '/* ================= audio:')+
  between('function blockColor(b)', '/* ================= view / rendering');
mkdirSync(new URL('dist/multiplayer/',root), {recursive:true});
writeFileSync(new URL('dist/multiplayer/engine.mjs',root),
  `// Generated from game/index.html; do not edit.\nconst view={}; const ui={toast(){}}; function sfx(){} function sfxAt(){}\n${engine}\nexport {newGame,step,C,HEROES,HERO_KEYS,teamEggs,mulberry32};\n`);
console.log('Built multiplayer simulation from the game source.');
