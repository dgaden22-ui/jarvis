// Распознаватель слова «Джарвис» (28.12.2026): считает прямо на этом компьютере, звук никуда не уходит.
// Звук 1,35 с → мел-спектр → отпечатки речи (openWakeWord, Apache 2.0) → своя сеть, обученная на записях голоса пользователь.
importScripts("ort.wasm.min.js");
let mel, emb, M, busy = false;
const f32 = (s) => new Float32Array(Uint8Array.from(atob(s), (c) => c.charCodeAt(0)).buffer);

async function init() {
  ort.env.wasm.numThreads = 1;
  ort.env.wasm.wasmPaths = self.location.href.replace(/[^/]*$/, "");
  const opt = { executionProviders: ["wasm"] };
  mel = await ort.InferenceSession.create("melspectrogram.onnx", opt);
  emb = await ort.InferenceSession.create("embedding_model.onnx", opt);
  M = await (await fetch("name_model.json", { cache: "no-cache" })).json();
  for (const n of M.nets) { n.w1 = f32(n.w1); n.b1 = f32(n.b1); n.w2 = f32(n.w2); }
}
async function score(x) {                       // x — Float32Array(21600), −1…1
  const pcm = Float32Array.from(x, (v) => Math.max(-32768, Math.min(32767, v * 32768)));
  const m = (await mel.run({ [mel.inputNames[0]]: new ort.Tensor("float32", pcm, [1, pcm.length]) }))[mel.outputNames[0]].data;
  const N = M.n, inp = new Float32Array(N * 76 * 32);
  for (let i = 0; i < N; i++) for (let k = 0; k < 76 * 32; k++) inp[i * 76 * 32 + k] = m[i * 8 * 32 + k] / 10 + 2;
  const e = (await emb.run({ [emb.inputNames[0]]: new ort.Tensor("float32", inp, [N, 76, 32, 1]) }))[emb.outputNames[0]].data;
  let sum = 0;
  for (const n of M.nets) {
    const H = M.hidden, h = Float64Array.from(n.b1);
    for (let i = 0; i < e.length; i++) for (let j = 0; j < H; j++) h[j] += e[i] * n.w1[i * H + j];
    let z = n.b2;
    for (let j = 0; j < H; j++) if (h[j] > 0) z += h[j] * n.w2[j];
    sum += 1 / (1 + Math.exp(-z));
  }
  return sum / M.nets.length;
}
const ready = init().then(() => postMessage({ ready: true }), (e) => postMessage({ error: String(e) }));
onmessage = async (ev) => {
  await ready;
  if (!M || busy) return;                       // не успеваем — кусок пропускаем, очередь не копим
  busy = true;
  try { const t = performance.now(); postMessage({ id: ev.data.id, p: await score(ev.data.x), ms: performance.now() - t }); }
  catch (e) { postMessage({ error: String(e) }); }
  busy = false;
};
