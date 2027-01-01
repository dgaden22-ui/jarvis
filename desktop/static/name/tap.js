// Звук микрофона кусками по 80 мс (16 кГц) — распознавателю имени.
class Tap extends AudioWorkletProcessor {
  constructor() { super(); this.b = new Float32Array(1280); this.n = 0; }
  process(inputs) {
    const x = inputs[0] && inputs[0][0];
    if (x) for (let i = 0; i < x.length; i++) {
      this.b[this.n++] = x[i];
      if (this.n === 1280) { this.port.postMessage(this.b); this.b = new Float32Array(1280); this.n = 0; }
    }
    return true;
  }
}
registerProcessor("jname-tap", Tap);
