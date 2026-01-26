class MaskEditor {
  constructor(container, options = {}) {
    this.container = container;
    this.brushSize = options.brushSize || 24;
    this.onChange = options.onChange || (() => {});
    this.imageUrl = null;
    this.maskCanvas = null;
    this.drawCanvas = null;
    this.ctx = null;
    this.drawCtx = null;
    this.isDrawing = false;
    this.mode = "brush";
    this._rectStart = null;
    this._lastPoint = null;
    this._loadGen = 0;
    this.naturalWidth = 0;
    this.naturalHeight = 0;
    this.width = 0;
    this.height = 0;
    this._build();
  }

  _build() {
    this.container.innerHTML = `
      <div class="mask-editor space-y-2">
        <div class="mask-editor-viewport relative overflow-hidden rounded-lg border border-subtle bg-black">
          <canvas class="mask-editor-base block max-h-64 w-full"></canvas>
          <canvas class="mask-editor-draw absolute inset-0 h-full w-full cursor-crosshair touch-none"></canvas>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <button type="button" data-mask-tool="brush" class="chip chip-active text-xs">Кисть</button>
          <button type="button" data-mask-tool="rect" class="chip text-xs">Прямоугольник</button>
          <button type="button" data-mask-tool="eraser" class="chip text-xs">Ластик</button>
          <label class="flex flex-1 items-center gap-2 text-xs text-muted min-w-[120px]">
            Размер
            <input type="range" data-mask-brush-size min="4" max="80" value="${this.brushSize}" class="flex-1 accent-neon-cyan">
          </label>
          <button type="button" data-mask-clear class="btn-ghost text-xs">Очистить</button>
        </div>
      </div>
    `;

    this.baseCanvas = this.container.querySelector(".mask-editor-base");
    this.drawCanvas = this.container.querySelector(".mask-editor-draw");
    this.ctx = this.baseCanvas?.getContext("2d") || null;
    this.drawCtx = this.drawCanvas?.getContext("2d") || null;
    this._snapshot = null;

    this.container.querySelector('[data-mask-tool="brush"]')?.addEventListener("click", () => this.setTool("brush"));
    this.container.querySelector('[data-mask-tool="rect"]')?.addEventListener("click", () => this.setTool("rect"));
    this.container.querySelector('[data-mask-tool="eraser"]')?.addEventListener("click", () => this.setTool("eraser"));
    this.container.querySelector("[data-mask-clear]")?.addEventListener("click", () => this.clear());
    this.container.querySelector("[data-mask-brush-size]")?.addEventListener("input", (e) => {
      this.brushSize = parseInt(e.target.value, 10);
    });

    if (this.drawCanvas) {
      this.drawCanvas.addEventListener("pointerdown", (e) => this._start(e));
      this.drawCanvas.addEventListener("pointermove", (e) => this._move(e));
      this.drawCanvas.addEventListener("pointerup", (e) => this._end(e));
      this.drawCanvas.addEventListener("pointercancel", (e) => this._end(e));
    }
  }

  setTool(tool) {
    this.mode = tool;
    this.container.querySelectorAll("[data-mask-tool]").forEach((btn) => {
      btn.classList.toggle("chip-active", btn.dataset.maskTool === tool);
    });
  }

  async loadImage(url) {
    const token = ++this._loadGen;
    this.imageUrl = url;
    let img;
    try {
      img = await this._loadImage(url);
    } catch {
      return;
    }
    if (token !== this._loadGen) return;
    if (!img.width || !img.height) return;
    if (!this.ctx || !this.drawCtx || !this.baseCanvas || !this.drawCanvas) return;

    this.naturalWidth = img.width;
    this.naturalHeight = img.height;
    const maxW = 512;
    let w = img.width;
    let h = img.height;
    if (w > maxW) {
      h = Math.round((h * maxW) / w);
      w = maxW;
    }
    if (!w || !h) return;

    this.width = w;
    this.height = h;
    this.baseCanvas.width = w;
    this.baseCanvas.height = h;
    this.drawCanvas.width = w;
    this.drawCanvas.height = h;
    this.ctx.drawImage(img, 0, 0, w, h);
    this.clear();
  }

  _loadImage(url) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => resolve(img);
      img.onerror = reject;
      img.src = url;
    });
  }

  clear() {
    if (!this.drawCtx || !this.width || !this.height) return;
    this.drawCtx.clearRect(0, 0, this.width, this.height);
    this._snapshot = null;
    this._lastPoint = null;
    this.onChange();
  }

  hasMask() {
    if (!this.drawCtx || !this.width || !this.height) return false;
    const data = this.drawCtx.getImageData(0, 0, this.width, this.height).data;
    for (let i = 3; i < data.length; i += 4) {
      if (data[i] > 10) return true;
    }
    return false;
  }

  exportMaskBlob() {
    const outW = this.naturalWidth || this.width;
    const outH = this.naturalHeight || this.height;
    if (!outW || !outH || !this.drawCtx || !this.width || !this.height) {
      return Promise.resolve(null);
    }

    const out = document.createElement("canvas");
    out.width = outW;
    out.height = outH;
    const octx = out.getContext("2d");
    if (!octx) return Promise.resolve(null);

    const drawn = this.drawCtx.getImageData(0, 0, this.width, this.height);
    const tmp = document.createElement("canvas");
    tmp.width = this.width;
    tmp.height = this.height;
    const tctx = tmp.getContext("2d");
    if (!tctx) return Promise.resolve(null);

    const maskData = tctx.createImageData(this.width, this.height);
    for (let i = 0; i < drawn.data.length; i += 4) {
      const alpha = drawn.data[i + 3];
      const v = alpha > 10 ? 255 : 0;
      maskData.data[i] = v;
      maskData.data[i + 1] = v;
      maskData.data[i + 2] = v;
      maskData.data[i + 3] = 255;
    }
    tctx.putImageData(maskData, 0, 0);
    octx.imageSmoothingEnabled = false;
    octx.drawImage(tmp, 0, 0, outW, outH);
    return new Promise((resolve) => out.toBlob(resolve, "image/png"));
  }

  _pos(event) {
    if (!this.drawCanvas) return { x: 0, y: 0 };
    const rect = this.drawCanvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return { x: 0, y: 0 };
    const scaleX = this.drawCanvas.width / rect.width;
    const scaleY = this.drawCanvas.height / rect.height;
    return {
      x: (event.clientX - rect.left) * scaleX,
      y: (event.clientY - rect.top) * scaleY,
    };
  }

  _start(event) {
    if (!this.drawCtx || !this.width || !this.height) return;
    event.preventDefault();
    this.drawCanvas?.setPointerCapture(event.pointerId);
    this.isDrawing = true;
    const pos = this._pos(event);
    this._lastPoint = pos;
    if (this.mode === "rect") {
      this._rectStart = pos;
      this._snapshot = this.drawCtx.getImageData(0, 0, this.width, this.height);
      return;
    }
    this._paintAt(pos.x, pos.y);
  }

  _move(event) {
    if (!this.isDrawing || !this.drawCtx || !this.width || !this.height) return;
    event.preventDefault();
    const pos = this._pos(event);
    if (this.mode === "rect" && this._rectStart && this._snapshot) {
      this.drawCtx.putImageData(this._snapshot, 0, 0);
      const x = Math.min(this._rectStart.x, pos.x);
      const y = Math.min(this._rectStart.y, pos.y);
      const w = Math.abs(pos.x - this._rectStart.x);
      const h = Math.abs(pos.y - this._rectStart.y);
      this.drawCtx.fillStyle = "rgba(255, 0, 170, 0.55)";
      this.drawCtx.fillRect(x, y, w, h);
      return;
    }
    if (this._lastPoint) {
      this._strokeLine(this._lastPoint.x, this._lastPoint.y, pos.x, pos.y);
    } else {
      this._paintAt(pos.x, pos.y);
    }
    this._lastPoint = pos;
  }

  _end(event) {
    if (!this.isDrawing) return;
    if (event?.pointerId != null) {
      try {
        this.drawCanvas?.releasePointerCapture(event.pointerId);
      } catch {
        /* pointer already released */
      }
    }
    this.isDrawing = false;
    this._rectStart = null;
    this._snapshot = null;
    this._lastPoint = null;
    this.onChange();
  }

  _strokeLine(x0, y0, x1, y1) {
    const dist = Math.hypot(x1 - x0, y1 - y0);
    const step = Math.max(1, this.brushSize / 4);
    if (dist === 0) {
      this._paintAt(x0, y0);
      return;
    }
    for (let d = 0; d <= dist; d += step) {
      const t = d / dist;
      this._paintAt(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t);
    }
  }

  _paintAt(x, y) {
    if (!this.drawCtx) return;
    this.drawCtx.globalCompositeOperation = this.mode === "eraser" ? "destination-out" : "source-over";
    this.drawCtx.fillStyle = "rgba(255, 0, 170, 0.75)";
    this.drawCtx.beginPath();
    this.drawCtx.arc(x, y, this.brushSize / 2, 0, Math.PI * 2);
    this.drawCtx.fill();
  }
}

window.MaskEditor = MaskEditor;
