"""Opens the neural networks: on the graphics chip where onnxruntime can use it (Core ML on a Mac, DirectML on Windows), else on the
processor. F828_DN=cpu forces the processor."""
import os


def gpu():
    """'coreml', 'dml' or None."""
    import onnxruntime as ort
    if os.environ.get('F828_DN') == 'cpu': return None
    have = ort.get_available_providers()
    return 'coreml' if 'CoreMLExecutionProvider' in have else 'dml' if 'DmlExecutionProvider' in have else None


def load(model, kind):
    import onnxruntime as ort
    o = ort.SessionOptions(); o.log_severity_level = 3; p = []
    # Macs: as an ML Program (Core ML's older NeuralNetwork format returns NaN with the denoise model)
    if kind == 'coreml': p = [('CoreMLExecutionProvider', {'ModelFormat': 'MLProgram', 'MLComputeUnits': 'CPUAndGPU'})]
    if kind == 'dml': p = ['DmlExecutionProvider']; o.enable_mem_pattern = False; o.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    return ort.InferenceSession(model, o, providers=p + ['CPUExecutionProvider'])


class Net:
    """One model. run(inputs) -> its first output; what the graphics chip cannot do, or returns with holes, is done by the processor."""
    def __init__(self, model):
        import threading
        self.model, self.s, self.c, self.kind, self.lock, self.one = model, None, None, None, threading.RLock(), threading.Lock()

    def cpu(self):
        with self.lock:
            if self.c is None: self.c = load(self.model, None)
            return self.c

    def session(self):
        with self.lock:
            if self.s is None:
                self.kind = gpu()
                if self.kind:
                    try: self.s = load(self.model, self.kind)
                    except Exception: self.kind = None
                self.s = self.s or self.cpu()
            return self.s

    def run(self, inputs):
        import numpy as np
        s = self.session()
        try:
            if self.kind == 'dml':                       # one call at a time
                with self.one: r = s.run(None, inputs)[0]
            else: r = s.run(None, inputs)[0]
            if self.kind is None or np.isfinite(r).all(): return r
        except Exception:
            if self.kind is None: raise
            with self.lock: self.s, self.kind = self.cpu(), None      # out of memory, driver lost: the processor from here on
        return self.cpu().run(None, inputs)[0]
