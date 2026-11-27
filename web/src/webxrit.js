import * as T from 'three';

/**
 * Lightweight decentralized WebXR Interaction Toolkit (inspired by WebXRIT, EICS 2026).
 * Separates Interactable, DirectInteractor (grip proximity), SocketInteractor (snap + preview),
 * plus World-Space 3D exhibit label & comfortable Snap Turning for immersive-vr sessions.
 */

// Compute exact local bounding box for a BufferGeometry, respecting drawRange for shared-buffer parts.
export function computeExactLocalBounds(geometry) {
  const pos = geometry.attributes.position;
  const box = new T.Box3();
  const v = new T.Vector3();
  const index = geometry.index;
  const range = geometry.drawRange;
  if (index) {
    const start = Math.max(0, range.start || 0);
    const end = Math.min(index.count, start + (Number.isFinite(range.count) ? range.count : index.count));
    for (let i = start; i < end; i++) {
      v.fromBufferAttribute(pos, index.getX(i));
      box.expandByPoint(v);
    }
  } else {
    const start = Math.max(0, range.start || 0);
    const end = Math.min(pos.count, start + (Number.isFinite(range.count) ? range.count : pos.count));
    for (let i = start; i < end; i++) {
      v.fromBufferAttribute(pos, i);
      box.expandByPoint(v);
    }
  }
  const sphere = new T.Sphere();
  box.getBoundingSphere(sphere);
  return { box, sphere };
}

export class WebXRInteractable {
  constructor(object, { id, title = '', kind = 'exhibit', localBounds = null, onSelect = null, onDeselect = null, onActivate = null } = {}) {
    this.object = object;
    this.id = id;
    this.title = title;
    this.kind = kind;
    this.localBounds = localBounds;
    this.selectedBy = null;
    this.socket = null;
    this.homeParent = object.parent;
    this.homePosition = object.position.clone();
    this.homeQuaternion = object.quaternion.clone();
    this.homeScale = object.scale.clone();
    this.selectListeners = onSelect ? [onSelect] : [];
    this.deselectListeners = onDeselect ? [onDeselect] : [];
    this.activateListeners = onActivate ? [onActivate] : [];
    this._worldCenter = new T.Vector3();
    this._worldScale = new T.Vector3();
    this.enabled = true;
  }

  captureHome() {
    this.homeParent = this.object.parent;
    this.homePosition.copy(this.object.position);
    this.homeQuaternion.copy(this.object.quaternion);
    this.homeScale.copy(this.object.scale);
  }

  getWorldSphere(targetCenter = this._worldCenter) {
    this.object.updateWorldMatrix(true, false);
    const lb = this.localBounds;
    if (lb) {
      targetCenter.copy(lb.sphere.center).applyMatrix4(this.object.matrixWorld);
      this.object.getWorldScale(this._worldScale);
      const maxScale = Math.max(this._worldScale.x, this._worldScale.y, this._worldScale.z);
      return { center: targetCenter, radius: lb.sphere.radius * maxScale };
    }
    this.object.getWorldPosition(targetCenter);
    return { center: targetCenter, radius: 0.45 };
  }

  emitSelect(interactor) {
    this.selectedBy = interactor;
    for (const fn of this.selectListeners) fn(this, interactor);
  }

  emitDeselect(interactor) {
    this.selectedBy = null;
    for (const fn of this.deselectListeners) fn(this, interactor);
  }

  activate(interactor) {
    for (const fn of this.activateListeners) fn(this, interactor);
  }
}

export class WebXRSocketInteractor {
  constructor(parent, {
    id,
    accepts,
    position,
    quaternion = new T.Quaternion(),
    scale = new T.Vector3(1, 1, 1),
    radius = 0.72,
    previewGeometry = null,
    ringRadius = 0.62,
    onSnap = null
  }) {
    this.id = id;
    this.accepts = accepts;
    this.radius = radius;
    this.onSnap = onSnap;
    this.attached = null;
    this.hovered = false;
    this.active = false;

    this.group = new T.Group();
    this.group.position.copy(position);
    this.group.quaternion.copy(quaternion);
    this.group.scale.copy(scale);
    parent.add(this.group);

    this.previewMat = new T.MeshBasicMaterial({
      color: 0xe8c77f,
      wireframe: false,
      transparent: true,
      opacity: 0.16,
      depthWrite: false,
      side: T.DoubleSide
    });
    this.wireMat = new T.MeshBasicMaterial({
      color: 0xffdf99,
      wireframe: true,
      transparent: true,
      opacity: 0.38,
      depthWrite: false
    });
    this.previewGroup = new T.Group();
    this.previewGroup.visible = false;
    this.group.add(this.previewGroup);

    if (previewGeometry) {
      const solid = new T.Mesh(previewGeometry, this.previewMat);
      const wire = new T.Mesh(previewGeometry, this.wireMat);
      solid.userData.ignoreRay = true;
      wire.userData.ignoreRay = true;
      solid.renderOrder = 4;
      wire.renderOrder = 5;
      this.previewGroup.add(solid, wire);
    }

    const ringGeo = new T.RingGeometry(Math.max(0.08, ringRadius - 0.03), ringRadius, 48);
    ringGeo.rotateX(-Math.PI / 2);
    this.ringMat = new T.MeshBasicMaterial({
      color: 0xf7cf7e,
      side: T.DoubleSide,
      transparent: true,
      opacity: 0.55,
      depthWrite: false
    });
    this.ring = new T.Mesh(ringGeo, this.ringMat);
    this.ring.userData.ignoreRay = true;
    this.ring.position.y = 0.015;
    this.previewGroup.add(this.ring);

    this._socketPos = new T.Vector3();
    this._itemPos = new T.Vector3();
    this._snapAnim = null;
  }

  canAccept(interactable) {
    if (!interactable) return false;
    if (typeof this.accepts === 'function') return this.accepts(interactable);
    return interactable.id === this.accepts;
  }

  distanceTo(interactable) {
    this.group.updateWorldMatrix(true, false);
    this.group.getWorldPosition(this._socketPos);
    const sphere = interactable.getWorldSphere(this._itemPos);
    return sphere.center.distanceTo(this._socketPos);
  }

  updatePreview(heldInteractable, now, forceShow = false) {
    const matching = heldInteractable && this.canAccept(heldInteractable);
    if (!matching && !forceShow) {
      this.previewGroup.visible = false;
      this.hovered = false;
      this.active = false;
      return false;
    }
    this.previewGroup.visible = true;
    const dist = matching ? this.distanceTo(heldInteractable) : Infinity;
    const inRange = matching && dist <= this.radius;
    this.hovered = inRange || forceShow;
    this.active = inRange;
    const pulse = 0.5 + 0.5 * Math.sin(now * 0.006);
    if (inRange) {
      this.previewMat.opacity = 0.24 + pulse * 0.14;
      this.wireMat.opacity = 0.55 + pulse * 0.25;
      this.previewMat.color.setHex(0xffe19c);
      this.ringMat.opacity = 0.72 + pulse * 0.22;
      this.ring.scale.setScalar(1.0 + pulse * 0.05);
    } else {
      this.previewMat.opacity = 0.11 + pulse * 0.05;
      this.wireMat.opacity = 0.24 + pulse * 0.1;
      this.previewMat.color.setHex(0xcfb172);
      this.ringMat.opacity = 0.34 + pulse * 0.12;
      this.ring.scale.setScalar(1.0);
    }
    return inRange;
  }

  snap(interactable, animate = true) {
    const obj = interactable.object;
    const startPos = new T.Vector3();
    const startQuat = new T.Quaternion();
    const startScale = new T.Vector3();
    obj.updateWorldMatrix(true, false);
    obj.getWorldPosition(startPos);
    obj.getWorldQuaternion(startQuat);
    obj.getWorldScale(startScale);

    const targetParent = interactable.homeParent || this.group.parent;
    targetParent.attach(obj);
    const localStartPos = obj.position.clone();
    const localStartQuat = obj.quaternion.clone();
    const localStartScale = obj.scale.clone();

    this.attached = interactable;
    interactable.socket = this;
    this.previewGroup.visible = false;
    this.hovered = false;
    this.active = false;

    if (!animate) {
      obj.position.copy(interactable.homePosition);
      obj.quaternion.copy(interactable.homeQuaternion);
      obj.scale.copy(interactable.homeScale);
      this._snapAnim = null;
    } else {
      this._snapAnim = {
        interactable,
        start: performance.now(),
        duration: 210,
        p0: localStartPos,
        q0: localStartQuat,
        s0: localStartScale
      };
    }
    this.onSnap?.(interactable, this);
  }

  tickSnap(now) {
    if (!this._snapAnim) return;
    const a = this._snapAnim;
    const u = Math.min(1, (now - a.start) / a.duration);
    const ease = 1 - Math.pow(1 - u, 3);
    const obj = a.interactable.object;
    obj.position.lerpVectors(a.p0, a.interactable.homePosition, ease);
    obj.quaternion.slerpQuaternions(a.q0, a.interactable.homeQuaternion, ease);
    obj.scale.lerpVectors(a.s0, a.interactable.homeScale, ease);
    if (u >= 1) this._snapAnim = null;
  }

  dispose() {
    this.previewMat.dispose();
    this.wireMat.dispose();
    this.ring.geometry.dispose();
    this.ringMat.dispose();
    this.group.parent?.remove(this.group);
  }
}

export class WebXRDirectInteractor {
  constructor(gripObject, { index = 0, radius = 0.28 } = {}) {
    this.grip = gripObject;
    this.index = index;
    this.radius = radius;
    this.contactInteractables = new Set(); // event-driven proximity set (WebXRIT §3.2)
    this.held = null;
    this.nearest = null;
    this._gripPos = new T.Vector3();
    this._itemPos = new T.Vector3();

    // Lightweight visual hand / grip collider indicator (only visible in XR)
    const geo = new T.SphereGeometry(0.045, 16, 12);
    this.indicatorMat = new T.MeshStandardMaterial({
      color: 0xd9bb7d,
      emissive: 0x453516,
      metalness: 0.4,
      roughness: 0.35,
      transparent: true,
      opacity: 0.88
    });
    this.indicator = new T.Mesh(geo, this.indicatorMat);
    this.indicator.visible = false;
    this.grip.add(this.indicator);
  }

  setVisible(v) {
    this.indicator.visible = v;
  }

  // Proximity trigger maintenance: emits virtual OnTriggerEnter / OnTriggerExit transitions.
  updateProximity(interactables) {
    this.grip.updateWorldMatrix(true, false);
    this.grip.getWorldPosition(this._gripPos);

    let best = null;
    let bestDist = Infinity;

    for (const item of interactables) {
      if (!item.enabled || (item.selectedBy && item.selectedBy !== this)) {
        if (this.contactInteractables.has(item)) this.contactInteractables.delete(item);
        continue;
      }
      const sphere = item.getWorldSphere(this._itemPos);
      const dist = this._gripPos.distanceTo(sphere.center);
      const overlapping = dist <= this.radius + sphere.radius;
      if (overlapping) {
        this.contactInteractables.add(item);
        if (dist < bestDist) {
          bestDist = dist;
          best = item;
        }
      } else if (this.contactInteractables.has(item)) {
        this.contactInteractables.delete(item);
      }
    }

    this.nearest = best;
    if (this.indicator.visible) {
      this.indicatorMat.emissive.setHex(this.held ? 0xb58632 : best ? 0x82682e : 0x302615);
      this.indicator.scale.setScalar(this.held ? 0.72 : best ? 1.18 : 1.0);
    }
    return best;
  }

  selectNearest() {
    if (this.held) return null;
    let best = null;
    let bestDist = Infinity;
    this.grip.updateWorldMatrix(true, false);
    this.grip.getWorldPosition(this._gripPos);
    for (const item of this.contactInteractables) {
      if (!item.enabled || item.selectedBy) continue;
      const sphere = item.getWorldSphere(this._itemPos);
      const dist = this._gripPos.distanceTo(sphere.center);
      if (dist < bestDist) {
        bestDist = dist;
        best = item;
      }
    }
    if (!best) return null;
    this.held = best;
    // Attach directly to grip pose so object tracks hand position and orientation 1:1.
    this.grip.attach(best.object);
    best.emitSelect(this);
    return best;
  }

  release(sockets = []) {
    if (!this.held) return { item: null, snapped: false };
    const item = this.held;
    this.held = null;
    let snapped = false;
    for (const socket of sockets) {
      if (socket.canAccept(item) && socket.distanceTo(item) <= socket.radius) {
        socket.snap(item, true);
        snapped = true;
        break;
      }
    }
    if (!snapped) {
      // Snap back to home socket cleanly so artifacts never get lost under the floor.
      const fallback = sockets.find(s => s.canAccept(item));
      if (fallback) {
        fallback.snap(item, true);
        snapped = true;
      } else if (item.homeParent) {
        item.homeParent.add(item.object);
        item.object.position.copy(item.homePosition);
        item.object.quaternion.copy(item.homeQuaternion);
        item.object.scale.copy(item.homeScale);
      }
    }
    item.emitDeselect(this);
    return { item, snapped };
  }
}

/**
 * Lightweight World-Space 3D exhibit placard for WebXR sessions (1 draw call).
 * Keeps cultural captions visible when DOM overlays disappear in immersive-vr.
 */
export class WorldSpaceLabel {
  constructor() {
    this.canvas = document.createElement('canvas');
    this.canvas.width = 640;
    this.canvas.height = 256;
    this.ctx = this.canvas.getContext('2d');
    this.texture = new T.CanvasTexture(this.canvas);
    this.texture.colorSpace = T.SRGBColorSpace;
    const geo = new T.PlaneGeometry(1.18, 0.47);
    const mat = new T.MeshBasicMaterial({ map: this.texture, transparent: true, opacity: 0.94, side: T.DoubleSide });
    this.mesh = new T.Mesh(geo, mat);
    this.mesh.visible = false;
    this.mesh.renderOrder = 6;
  }

  update({ id = '', title = '', english = '', about = '', hint = '' }) {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, 640, 256);
    ctx.fillStyle = 'rgba(17, 27, 30, 0.92)';
    ctx.fillRect(4, 4, 632, 248);
    ctx.strokeStyle = '#c7aa72';
    ctx.lineWidth = 3;
    ctx.strokeRect(4, 4, 632, 248);

    ctx.fillStyle = '#e4c995';
    ctx.font = '600 18px monospace';
    ctx.fillText(`NOCTURNE  /  ${id}`, 28, 38);

    ctx.fillStyle = '#f6f1e4';
    ctx.font = '600 34px "Noto Serif CJK SC", "Microsoft YaHei", serif';
    ctx.fillText(title, 28, 84);

    ctx.fillStyle = '#cfb382';
    ctx.font = 'italic 20px Georgia, serif';
    ctx.fillText(english, 28, 114);

    ctx.fillStyle = '#d9ddd6';
    ctx.font = '20px "Noto Sans CJK SC", "Microsoft YaHei", sans-serif';
    const maxW = 584;
    let line = '';
    let y = 152;
    for (const ch of about) {
      if (ctx.measureText(line + ch).width > maxW) {
        ctx.fillText(line, 28, y);
        line = ch;
        y += 28;
        if (y > 208) break;
      } else line += ch;
    }
    if (line && y <= 208) ctx.fillText(line, 28, y);

    if (hint) {
      ctx.fillStyle = '#a7c9c2';
      ctx.font = '16px "Noto Sans CJK SC", "Microsoft YaHei", sans-serif';
      ctx.fillText(hint, 28, 236);
    }
    this.texture.needsUpdate = true;
  }

  placeNear(targetPos, cameraPos) {
    this.mesh.position.set(targetPos.x + 1.15, Math.max(1.45, targetPos.y + 0.95), targetPos.z + 0.45);
    this.mesh.lookAt(cameraPos.x, this.mesh.position.y, cameraPos.z);
  }
}

/**
 * Comfortable Snap Turning helper (addresses WebXRIT §7 motion-sickness note).
 * Consumes right-hand thumbstick X axis with deadzone + cooldown.
 */
export class SnapTurnController {
  constructor({ angleRad = Math.PI / 6, threshold = 0.65, releaseThreshold = 0.25 } = {}) {
    this.angleRad = angleRad;
    this.threshold = threshold;
    this.releaseThreshold = releaseThreshold;
    this.armed = true;
  }

  poll(xrSession, rig) {
    if (!xrSession) return 0;
    let axisX = 0;
    for (const source of xrSession.inputSources) {
      if (!source.gamepad || source.gamepad.axes.length < 3) continue;
      const x = source.gamepad.axes.length >= 4 ? source.gamepad.axes[2] : source.gamepad.axes[0];
      if (source.handedness === 'right' || Math.abs(x) > Math.abs(axisX)) axisX = x;
    }
    if (Math.abs(axisX) < this.releaseThreshold) {
      this.armed = true;
      return 0;
    }
    if (this.armed && Math.abs(axisX) >= this.threshold) {
      this.armed = false;
      const delta = axisX > 0 ? -this.angleRad : this.angleRad;
      rig.rotation.y += delta;
      return delta;
    }
    return 0;
  }
}
