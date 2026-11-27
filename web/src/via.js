import * as T from 'three';

export function rankExhibits(room, camera, roomBounds) {
  camera.updateWorldMatrix(true, false);
  const matrix = new T.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
  const frustum = new T.Frustum().setFromProjectionMatrix(matrix);
  const eye = camera.getWorldPosition(new T.Vector3());
  const forward = camera.getWorldDirection(new T.Vector3());
  const box = new T.Box3();
  const intersects = bounds => frustum.intersectsBox(
    box.set(box.min.fromArray(bounds.worldMin), box.max.fromArray(bounds.worldMax))
  );
  const ordered = room.exhibits.map(({variant, id, model}) => {
    const bounds = roomBounds.exhibits[variant];
    const direction = new T.Vector3().fromArray(bounds.center).sub(eye);
    const dist = direction.length();
    const angle = Math.acos(T.MathUtils.clamp(direction.normalize().dot(forward), -1, 1));
    return {variant, id, model, inView:intersects(bounds), angleDeg:T.MathUtils.radToDeg(angle), dist,
      loBytes:bounds.loBytes, hiBytes:bounds.hiBytes};
  });
  ordered.sort((a, b) => Number(b.inView) - Number(a.inView) ||
    a.angleDeg - b.angleDeg || a.dist - b.dist || a.variant - b.variant);
  ordered.forEach((exhibit, index) => { exhibit.rank = index + 1; });
  return {ordered, inViewVariants:ordered.filter(e => e.inView).map(e => e.variant),
    outViewVariants:ordered.filter(e => !e.inView).map(e => e.variant),
    muralInView:intersects(roomBounds.mural)};
}

// Start only the highest outstanding tier. Drain active work before entering the next tier.
export class PriorityQueue {
  constructor(concurrency = 3) {
    this.concurrency = concurrency;
    this.tasks = [];
  }

  add(priority, run) {
    this.tasks.push({priority, seq:this.tasks.length, run});
  }

  async run() {
    this.tasks.sort((a, b) => a.priority - b.priority || a.seq - b.seq);
    let next = 0;
    while (next < this.tasks.length) {
      const tier = this.tasks[next].priority;
      const start = next;
      while (this.tasks[next]?.priority === tier) next++;
      let cursor = start;
      const workers = Array.from({length:Math.min(this.concurrency, next - start)}, async () => {
        while (cursor < next) await this.tasks[cursor++].run();
      });
      const outcomes = await Promise.allSettled(workers);
      const failure = outcomes.find(result => result.status === 'rejected');
      if (failure) throw failure.reason;
    }
  }
}

export function createVisit(hall, roomKey, ranking, trigger_ms, camera) {
  const {ordered, inViewVariants, outViewVariants, muralInView} = ranking;
  return {hall, roomKey, trigger_ms, camera, ranking:ordered, inViewVariants, outViewVariants, muralInView,
    inViewCount:inViewVariants.length, totalCount:ordered.length,
    inViewLoBytes:ordered.reduce((sum, e) => sum + (e.inView ? e.loBytes : 0), 0),
    totalLoBytes:ordered.reduce((sum, e) => sum + e.loBytes, 0),
    inViewHiBytes:ordered.reduce((sum, e) => sum + (e.inView ? e.hiBytes : 0), 0),
    totalHiBytes:ordered.reduce((sum, e) => sum + e.hiBytes, 0),
    exhibits:Object.fromEntries(ordered.map(e => [e.variant, {inView:e.inView,
      loFetchStart_ms:null, loDecoded_ms:null, loRendered_ms:null,
      hiFetchStart_ms:null, hiDecoded_ms:null, hiRendered_ms:null}])),
    first_frame_ms:null, first_inview_lo_ms:null, inview_lo_complete_ms:null,
    inview_hi_complete_ms:null, hall_lo_complete_ms:null, hall_complete_ms:null,
    abs_inview_lo_complete_ms:null, abs_inview_hi_complete_ms:null, abs_hall_complete_ms:null};
}

export function submitVisit(visit, gallery, end) {
  const elapsed = end - visit.trigger_ms;
  visit.first_frame_ms ??= elapsed;
  let visibleLo = 0, visibleHi = 0, allLo = 0, allHi = 0;
  for (const [variant, asset] of gallery.assetTimes.entries()) {
    const sample = visit.exhibits[variant];
    Object.assign(sample, asset);
    const exhibit = gallery.exhibits[variant];
    if (exhibit.loReady) {
      sample.loRendered_ms ??= end;
      allLo++;
      if (sample.inView) visibleLo++;
    }
    if (exhibit.hiReady) {
      sample.hiRendered_ms ??= end;
      allHi++;
      if (sample.inView) visibleHi++;
    }
  }
  if (visibleLo) visit.first_inview_lo_ms ??= elapsed;
  if (visibleLo && visibleLo === visit.inViewCount && visit.inview_lo_complete_ms === null) {
    visit.inview_lo_complete_ms = elapsed;
    visit.abs_inview_lo_complete_ms = end;
  }
  if (visibleHi && visibleHi === visit.inViewCount && visit.inview_hi_complete_ms === null) {
    visit.inview_hi_complete_ms = elapsed;
    visit.abs_inview_hi_complete_ms = end;
  }
  if (allLo === visit.totalCount) visit.hall_lo_complete_ms ??= elapsed;
  if (allHi === visit.totalCount && gallery.assetsReady) {
    visit.hall_complete_ms = elapsed;
    visit.abs_hall_complete_ms = end;
  }
}
