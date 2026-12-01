// Spec-compliant pure-software WebXR Device API emulator for automated immersive-vr verification.
// Injected via CDP Page.addScriptToEvaluateOnNewDocument so production web/src/main.js runs unmodified.
(() => {
  function quatFromLook(ox, oy, oz, tx, ty, tz) {
    // Three.js camera/controller forward is -Z
    let fx = ox - tx, fy = oy - ty, fz = oz - tz;
    const fl = Math.hypot(fx, fy, fz) || 1;
    fx /= fl; fy /= fl; fz /= fl; // +Z axis points away from target
    let ux = 0, uy = 1, uz = 0;
    if (Math.abs(fy) > 0.99) { ux = 0; uy = 0; uz = 1; }
    let rx = uy * fz - uz * fy, ry = uz * fx - ux * fz, rz = ux * fy - uy * fx;
    const rl = Math.hypot(rx, ry, rz) || 1;
    rx /= rl; ry /= rl; rz /= rl;
    ux = fy * rz - fz * ry; uy = fz * rx - fx * rz; uz = fx * ry - fy * rx;
    // Rotation matrix [r, u, f] -> quaternion
    const m00 = rx, m01 = ux, m02 = fx;
    const m10 = ry, m11 = uy, m12 = fy;
    const m20 = rz, m21 = uz, m22 = fz;
    const tr = m00 + m11 + m22;
    let qx, qy, qz, qw;
    if (tr > 0) {
      const s = Math.sqrt(tr + 1.0) * 2;
      qw = 0.25 * s; qx = (m21 - m12) / s; qy = (m02 - m20) / s; qz = (m10 - m01) / s;
    } else if (m00 > m11 && m00 > m22) {
      const s = Math.sqrt(1.0 + m00 - m11 - m22) * 2;
      qw = (m21 - m12) / s; qx = 0.25 * s; qy = (m01 + m10) / s; qz = (m02 + m20) / s;
    } else if (m11 > m22) {
      const s = Math.sqrt(1.0 + m11 - m00 - m22) * 2;
      qw = (m02 - m20) / s; qx = (m01 + m10) / s; qy = 0.25 * s; qz = (m12 + m21) / s;
    } else {
      const s = Math.sqrt(1.0 + m22 - m00 - m11) * 2;
      qw = (m10 - m01) / s; qx = (m02 + m20) / s; qy = (m12 + m21) / s; qz = 0.25 * s;
    }
    return { x: qx, y: qy, z: qz, w: qw };
  }

  function makeMatrix(pos, ori) {
    const { x, y, z, w } = ori;
    const x2 = x + x, y2 = y + y, z2 = z + z;
    const xx = x * x2, xy = x * y2, xz = x * z2;
    const yy = y * y2, yz = y * z2, zz = z * z2;
    const wx = w * x2, wy = w * y2, wz = w * z2;
    return new Float32Array([
      1 - (yy + zz), xy + wz, xz - wy, 0,
      xy - wz, 1 - (xx + zz), yz + wx, 0,
      xz + wy, yz - wx, 1 - (xx + yy), 0,
      pos.x, pos.y, pos.z, 1
    ]);
  }

  function perspective(fovRad, aspect, near, far) {
    const f = 1.0 / Math.tan(fovRad / 2);
    const nf = 1 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, 2 * far * near * nf, 0
    ]);
  }

  class SimXRRigidTransform {
    constructor(pos = {}, ori = {}) {
      this.position = { x: pos.x || 0, y: pos.y || 0, z: pos.z || 0, w: 1 };
      const qx = ori.x || 0, qy = ori.y || 0, qz = ori.z || 0, qw = ori.w !== undefined ? ori.w : 1;
      const len = Math.hypot(qx, qy, qz, qw) || 1;
      this.orientation = { x: qx / len, y: qy / len, z: qz / len, w: qw / len };
      this.matrix = makeMatrix(this.position, this.orientation);
    }
    get inverse() {
      const q = this.orientation;
      const iq = { x: -q.x, y: -q.y, z: -q.z, w: q.w };
      const im = makeMatrix({ x: 0, y: 0, z: 0 }, iq);
      const px = this.position.x, py = this.position.y, pz = this.position.z;
      const ip = {
        x: -(im[0] * px + im[4] * py + im[8] * pz),
        y: -(im[1] * px + im[5] * py + im[9] * pz),
        z: -(im[2] * px + im[6] * py + im[10] * pz)
      };
      return new SimXRRigidTransform(ip, iq);
    }
  }

  class SimXRWebGLLayer {
    constructor(session, gl, opts = {}) {
      this._session = session;
      this._gl = gl;
      this.antialias = opts.antialias !== false;
      this.ignoreDepthValues = false;
      this.framebuffer = null;
      this.framebufferWidth = gl.drawingBufferWidth || 960;
      this.framebufferHeight = gl.drawingBufferHeight || 540;
    }
    getViewport(view) {
      const w = this._gl.drawingBufferWidth || this.framebufferWidth;
      const h = this._gl.drawingBufferHeight || this.framebufferHeight;
      this.framebufferWidth = w;
      this.framebufferHeight = h;
      const hw = Math.floor(w / 2);
      return view.eye === 'left'
        ? { x: 0, y: 0, width: hw, height: h }
        : { x: hw, y: 0, width: w - hw, height: h };
    }
    static getNativeFramebufferScaleFactor() { return 1.0; }
  }

  class SimXRReferenceSpace extends EventTarget {
    constructor(type) { super(); this._type = type; }
    getOffsetReferenceSpace() { return this; }
  }

  const simState = {
    activeSession: null,
    frameCount: 0,
    viewerPos: { x: 0, y: 1.65, z: 0 },
    viewerOri: { x: 0, y: 0, z: 0, w: 1 },
    ipd: 0.064,
    controllers: [
      {
        handedness: 'right',
        rayPos: { x: 0.2, y: 1.4, z: -0.3 },
        rayOri: { x: 0, y: 0, z: 0, w: 1 },
        gripPos: { x: 0.2, y: 1.4, z: -0.3 },
        gripOri: { x: 0, y: 0, z: 0, w: 1 },
        axes: [0, 0, 0, 0]
      },
      {
        handedness: 'left',
        rayPos: { x: -0.2, y: 1.4, z: -0.3 },
        rayOri: { x: 0, y: 0, z: 0, w: 1 },
        gripPos: { x: -0.2, y: 1.4, z: -0.3 },
        gripOri: { x: 0, y: 0, z: 0, w: 1 },
        axes: [0, 0, 0, 0]
      }
    ]
  };

  function makeInputSource(ctrl, idx) {
    const raySpace = { _kind: 'ray', _idx: idx };
    const gripSpace = { _kind: 'grip', _idx: idx };
    return {
      handedness: ctrl.handedness,
      targetRayMode: 'tracked-pointer',
      targetRaySpace: raySpace,
      gripSpace: gripSpace,
      profiles: ['oculus-touch-v3', 'generic-trigger-squeeze-thumbstick'],
      gamepad: {
        id: 'Simulated Quest Touch ' + ctrl.handedness,
        index: idx,
        connected: true,
        mapping: 'xr-standard',
        get axes() { return ctrl.axes; },
        buttons: Array.from({ length: 6 }, () => ({ pressed: false, touched: false, value: 0 }))
      }
    };
  }

  class SimXRSession extends EventTarget {
    constructor(mode, opts) {
      super();
      this.mode = mode;
      this.environmentBlendMode = 'opaque';
      this.visibilityState = 'visible';
      this.enabledFeatures = ['local-floor', 'local'];
      this.renderState = { baseLayer: null, depthNear: 0.04, depthFar: 80.0 };
      this._sources = simState.controllers.map((c, i) => makeInputSource(c, i));
      this._rafId = 1;
      this._callbacks = new Map();
      this._ended = false;
      this._lastFrame = null;
      this._loop = this._loop.bind(this);
      this._rafHandle = window.requestAnimationFrame(this._loop);
      setTimeout(() => {
        const ev = new Event('inputsourceschange');
        ev.session = this; ev.added = this._sources; ev.removed = [];
        this.dispatchEvent(ev);
      }, 20);
    }
    get inputSources() { return this._sources; }
    updateRenderState(state) { Object.assign(this.renderState, state); }
    requestReferenceSpace(type) { return Promise.resolve(new SimXRReferenceSpace(type)); }
    requestAnimationFrame(cb) {
      const id = this._rafId++;
      this._callbacks.set(id, cb);
      return id;
    }
    cancelAnimationFrame(id) { this._callbacks.delete(id); }
    _buildFrame() {
      const session = this;
      const layer = this.renderState.baseLayer;
      const w = layer ? layer.framebufferWidth : 960;
      const h = layer ? layer.framebufferHeight : 540;
      const aspect = Math.max(0.5, (w / 2) / Math.max(1, h));
      const proj = perspective(42 * Math.PI / 180, aspect, this.renderState.depthNear || 0.04, this.renderState.depthFar || 80);
      const halfIpd = simState.ipd / 2;
      const vp = simState.viewerPos, vo = simState.viewerOri;
      const leftView = {
        eye: 'left', projectionMatrix: proj,
        transform: new SimXRRigidTransform({ x: vp.x - halfIpd, y: vp.y, z: vp.z }, vo)
      };
      const rightView = {
        eye: 'right', projectionMatrix: proj,
        transform: new SimXRRigidTransform({ x: vp.x + halfIpd, y: vp.y, z: vp.z }, vo)
      };
      return {
        session,
        getViewerPose() {
          return {
            transform: new SimXRRigidTransform(vp, vo),
            views: [leftView, rightView],
            emulatedPosition: false
          };
        },
        getPose(space) {
          if (!space || !space._kind) return null;
          const ctrl = simState.controllers[space._idx];
          if (space._kind === 'ray') {
            return { transform: new SimXRRigidTransform(ctrl.rayPos, ctrl.rayOri), emulatedPosition: false };
          }
          return { transform: new SimXRRigidTransform(ctrl.gripPos, ctrl.gripOri), emulatedPosition: false };
        }
      };
    }
    _loop(ts) {
      if (this._ended) return;
      simState.frameCount++;
      const frame = this._buildFrame();
      this._lastFrame = frame;
      const cbs = [...this._callbacks.values()];
      this._callbacks.clear();
      for (const cb of cbs) cb(ts, frame);
      this._rafHandle = window.requestAnimationFrame(this._loop);
    }
    _fireInput(type, idx = 0) {
      const ev = new Event(type);
      ev.frame = this._lastFrame || this._buildFrame();
      ev.inputSource = this._sources[idx];
      this.dispatchEvent(ev);
    }
    end() {
      if (this._ended) return Promise.resolve();
      this._ended = true;
      window.cancelAnimationFrame(this._rafHandle);
      this._callbacks.clear();
      simState.activeSession = null;
      const ev = new Event('end');
      ev.session = this;
      this.dispatchEvent(ev);
      return Promise.resolve();
    }
  }

  if (window.WebGLRenderingContext) {
    WebGLRenderingContext.prototype.makeXRCompatible = function () { this._xrCompat = true; return Promise.resolve(); };
    const origGet1 = WebGLRenderingContext.prototype.getContextAttributes;
    WebGLRenderingContext.prototype.getContextAttributes = function () {
      const a = origGet1.call(this) || {};
      return Object.assign({}, a, { xrCompatible: true });
    };
  }
  if (window.WebGL2RenderingContext) {
    WebGL2RenderingContext.prototype.makeXRCompatible = function () { this._xrCompat = true; return Promise.resolve(); };
    const origGet2 = WebGL2RenderingContext.prototype.getContextAttributes;
    WebGL2RenderingContext.prototype.getContextAttributes = function () {
      const a = origGet2.call(this) || {};
      return Object.assign({}, a, { xrCompatible: true });
    };
  }
  window.XRWebGLLayer = SimXRWebGLLayer;
  window.XRRigidTransform = SimXRRigidTransform;

  const xrSystem = {
    isSessionSupported(mode) { return Promise.resolve(mode === 'immersive-vr'); },
    requestSession(mode, opts = {}) {
      if (mode !== 'immersive-vr') return Promise.reject(new DOMException('Unsupported mode', 'NotSupportedError'));
      const s = new SimXRSession(mode, opts);
      simState.activeSession = s;
      return Promise.resolve(s);
    }
  };
  Object.defineProperty(navigator, 'xr', { value: xrSystem, configurable: true });

  // Helper API for automated WebXR session verification (poses are in local-floor / rig space)
  window.__xrSim = {
    state: () => ({
      active: !!simState.activeSession,
      frameCount: simState.frameCount,
      views: simState.activeSession ? 2 : 0,
      ipd: simState.ipd,
      inputSources: simState.activeSession ? simState.activeSession.inputSources.length : 0
    }),
    aimRay(idx, ox, oy, oz, tx, ty, tz) {
      const c = simState.controllers[idx];
      c.rayPos = { x: ox, y: oy, z: oz };
      c.rayOri = quatFromLook(ox, oy, oz, tx, ty, tz);
    },
    setGrip(idx, gx, gy, gz) {
      const c = simState.controllers[idx];
      c.gripPos = { x: gx, y: gy, z: gz };
      c.gripOri = { x: 0, y: 0, z: 0, w: 1 };
    },
    setThumbstickX(idx, val) {
      simState.controllers[idx].axes[2] = val;
    },
    fireSelect(idx = 0) {
      const s = simState.activeSession;
      if (!s) throw new Error('No active XRSession');
      s._fireInput('selectstart', idx);
      s._fireInput('select', idx);
      s._fireInput('selectend', idx);
    },
    fireSqueezeStart(idx = 0) {
      const s = simState.activeSession;
      if (!s) throw new Error('No active XRSession');
      s._fireInput('squeezestart', idx);
    },
    fireSqueezeEnd(idx = 0) {
      const s = simState.activeSession;
      if (!s) throw new Error('No active XRSession');
      s._fireInput('squeeze', idx);
      s._fireInput('squeezeend', idx);
    },
    endSession() {
      return simState.activeSession ? simState.activeSession.end() : Promise.resolve();
    }
  };
})();
