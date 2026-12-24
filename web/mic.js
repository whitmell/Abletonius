class Mic extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(2048);
    this.at = 0;
  }
  process(inputs) {
    const samples = inputs[0][0];
    if (samples) for (const sample of samples) {
      this.block[this.at++] = sample;
      if (this.at === this.block.length) {
        this.port.postMessage(this.block);
        this.at = 0;
      }
    }
    return true;
  }
}
registerProcessor("mic", Mic);
