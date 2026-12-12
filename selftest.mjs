// Offline self-test for the browser receiver. No phone, no DOM.
//
// It extracts the SAME decoder core that ships inside index.html (the block between
// //__CORE_START__ and //__CORE_END__), then feeds it a synthetic magnetometer stream for a
// known message at a realistic phone rate (~50 Hz, jittered) with drift and noise, and
// checks it recovers the message with CRC OK.
//
// Run:  node selftest.mjs
import fs from "node:fs";
import vm from "node:vm";

const html = fs.readFileSync(new URL("./index.html", import.meta.url), "utf8");
let core = html.split("//__CORE_START__")[1].split("//__CORE_END__")[0];
core = core.slice(core.indexOf("\n") + 1);   // drop the rest of the START marker line
if (!core || core.length < 500) { console.error("could not extract decoder core from receiver.html"); process.exit(1); }
const ctx = { module: { exports: {} }, Math, Object, Uint8Array, Float64Array, Array, String, Error, isNaN };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(core, ctx);
const CORE = ctx.module.exports;
if (!CORE || !CORE.decodeSignal) { console.error("core did not export decodeSignal"); process.exit(1); }

// small reproducible PRNG
function mulberry32(a){ return function(){ a|=0; a=a+0x6D2B79F5|0; let t=Math.imul(a^a>>>15,1|a);
  t=t+Math.imul(t^t>>>7,61|t)^t; return ((t^t>>>14)>>>0)/4294967296; }; }
let rnd = mulberry32(12345);
function gauss(sd){ let u=1-rnd(), v=rnd(); return Math.sqrt(-2*Math.log(u))*Math.cos(2*Math.PI*v)*sd; }

// build a synthetic non-uniform magnetometer stream carrying `message` on the z axis
function simulate(message, bitS, swing, noise, rateHz){
  const payload = Array.from(message).map(c=>c.charCodeAt(0));
  const frame = CORE.buildFrameBits(payload);
  const half = bitS/2, lead = 4.0;
  const total = 2*lead + frame.halfbits.length*half;
  const t=[], x=[], y=[], z=[];
  let now = 0, dtNom = 1/rateHz;
  while(now < total){
    // value at this instant
    let zi = 0;
    const rel = now - lead;
    if(rel >= 0){ const k = Math.floor(rel/half);
      if(k>=0 && k<frame.halfbits.length && frame.halfbits[k]===1) zi = swing; }
    const drift = 6.0*Math.sin(2*Math.PI*now/37.0) + 0.02*now;
    t.push(now);
    z.push(zi + drift + gauss(noise));
    x.push(25.0 + gauss(noise));
    y.push(-8.0 + gauss(noise));
    now += dtNom*(0.8 + 0.4*rnd());         // jitter the sample spacing +/-20%
  }
  return { t, V:[x,y,z], expect:{length:payload.length, crc:frame.crc} };
}

function runOne(message, bitS, swing, noise, rate){
  const sim = simulate(message, bitS, swing, noise, rate);
  const rs = CORE.resampleUniform(sim.t, sim.V);
  let res; try { res = CORE.decodeSignal(rs.t, rs.V, rs.dt, bitS); }
  catch(e){ return { ok:false, note:e.message }; }
  const text = res.frame ? CORE.payloadToText(res.frame.payload) : null;
  const ok = !!(res.frame && res.frame.crc_ok && text===message);
  return { ok, text, crc_ok: !!(res.frame&&res.frame.crc_ok),
           swing: res.status.swing_uT, peak: res.status.peak,
           rate: (1/rs.dt), expect: sim.expect,
           crc: res.frame?res.frame.crc_received:null };
}

let pass = true;
const T = CORE.TEST;
console.log(`known-good vector: "${T.message}", length ${T.length}, CRC 0x${T.crc.toString(16)}`);

// protocol sanity: our own frame builder must produce the documented CRC
const vecCrc = CORE.buildFrameBits(Array.from(T.message).map(c=>c.charCodeAt(0))).crc;
console.log(`frame builder CRC check: 0x${vecCrc.toString(16)} ` +
  (vecCrc===T.crc ? "OK" : `MISMATCH (expected 0x${T.crc.toString(16)})`));
if(vecCrc!==T.crc) pass=false;

console.log("\nsimulate ~50 Hz phone stream -> decode (z carries the signal):");
const cases = [
  // message, bit, swing uT, noise uT, rate Hz, must-pass?
  [T.message, 1.0, 1.6, 0.8, 50, true],
  [T.message, 0.5, 1.6, 0.8, 50, true],
  [T.message, 1.0, 20.0, 0.8, 50, true],   // spot-A sized signal
  [T.message, 0.25, 1.6, 0.8, 50, false],  // fast rate at slow sampling: reported, not required
];
for(const [m,bit,sw,ns,rate,must] of cases){
  const r = runOne(m,bit,sw,ns,rate);
  const verdict = r.ok ? "PASS" : (must ? "FAIL" : "(miss, not required)");
  console.log(`  bit ${String(bit).padStart(4)}s  swing ${String(sw).padStart(4)}uT  rate ~${r.rate?r.rate.toFixed(0):"?"}Hz` +
    `  crc ${r.crc_ok?"OK ":"-- "}  msg ${JSON.stringify(r.text)}  swingMeas ${r.swing?r.swing.toFixed(2):"-"}  ${verdict}`);
  if(must && !r.ok) pass=false;
}

console.log("\nnegative control (signal far too small - must NOT falsely decode):");
const neg = runOne(T.message, 1.0, 0.03, 0.8, 50);
console.log(`  swing 0.03uT -> crc ${neg.crc_ok?"OK (BAD!)":"-- (correctly rejected)"}`);
if(neg.crc_ok) pass=false;

// manual-decode path (decodeAuto) with auto bit-duration list
console.log("\nauto bit-duration (decodeAuto over [1,0.5,0.25]):");
{
  const sim = simulate(T.message, 0.5, 1.6, 0.8, 50);
  const rs = CORE.resampleUniform(sim.t, sim.V);
  let res=null; try{ res=CORE.decodeAuto(rs.t, rs.V, rs.dt, [1,0.5,0.25]); }catch(e){}
  const ok = !!(res && res.frame && res.frame.crc_ok &&
                CORE.payloadToText(res.frame.payload)===T.message);
  console.log(`  locked ${res?res.status.bit_s:"?"} s/bit  crc ${res&&res.frame&&res.frame.crc_ok?"OK":"--"}  ${ok?"PASS":"FAIL"}`);
  if(!ok) pass=false;
}

console.log("\nSELFTEST: " + (pass ? "PASS" : "FAIL"));
process.exit(pass ? 0 : 1);
