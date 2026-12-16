import assert from 'node:assert/strict';
import test from 'node:test';
import {
  mapClickToNormalizedROI,
  computeContainedImageRect,
  mapNormalizedROIToContainerPx,
  normalizeSystemStatusPayload,
} from './roiGeometry.js';

test('16:9 image (1280x720) inside 4:3 container (800x600) subtracts 75px vertical letterbox', () => {
  const box = computeContainedImageRect(1280, 720, 800, 600);
  assert.equal(box.renderedWidth, 800);
  assert.equal(box.renderedHeight, 450);
  assert.equal(box.offsetX, 0);
  assert.equal(box.offsetY, 75);

  assert.deepEqual(mapClickToNormalizedROI(0, 75, 1280, 720, 800, 600), [0, 0]);
  assert.deepEqual(mapClickToNormalizedROI(400, 300, 1280, 720, 800, 600), [0.5, 0.5]);
  assert.equal(mapClickToNormalizedROI(400, 40, 1280, 720, 800, 600), null);
});

test('4:3 image (640x480) inside 16:9 container (1280x720) subtracts horizontal pillarbox', () => {
  const box = computeContainedImageRect(640, 480, 1280, 720);
  assert.equal(box.renderedWidth, 960);
  assert.equal(box.renderedHeight, 720);
  assert.equal(box.offsetX, 160);
  assert.equal(box.offsetY, 0);

  assert.equal(mapClickToNormalizedROI(100, 360, 640, 480, 1280, 720), null);
  assert.deepEqual(mapClickToNormalizedROI(1120, 720, 640, 480, 1280, 720), [1, 1]);
});

test('Unloaded image (naturalWidth=0 or NaN) safely returns null without NaN', () => {
  assert.equal(mapClickToNormalizedROI(200, 200, 0, 0, 800, 600), null);
  assert.equal(mapNormalizedROIToContainerPx(0.5, 0.5, 0, 0, 800, 600), null);
});

test('Round-trip ROI invariance across window resize, 16:10 fullscreen, and fractional browser zoom', () => {
  const roiVertex = [0.25, 0.75];
  const viewports = [
    [960, 540],            // exact 16:9 window
    [740, 620],            // resized narrow window (letterbox)
    [2560, 1600],          // 16:10 fullscreen monitor
    [1024 / 1.25, 640 / 1.25], // 125% fractional CSS browser zoom
    [1024 / 0.8, 640 / 0.8],   // 80% fractional CSS browser zoom
  ];

  for (const [bw, bh] of viewports) {
    const px = mapNormalizedROIToContainerPx(roiVertex[0], roiVertex[1], 1280, 720, bw, bh);
    assert.notEqual(px, null);
    const back = mapClickToNormalizedROI(px[0], px[1], 1280, 720, bw, bh);
    assert.notEqual(back, null);
    assert.ok(Math.abs(back[0] - roiVertex[0]) <= 1e-3);
    assert.ok(Math.abs(back[1] - roiVertex[1]) <= 1e-3);
  }
});

test('Legacy M0 status payload without V2 behavior fields normalizes cleanly without undefined crashes', () => {
  const legacyM0 = {
    is_armed: true,
    alarm_active: false,
    door_state: 'CLOSED',
    pir_state: 'STILL',
    mqtt_connected: false,
  };
  const norm = normalizeSystemStatusPayload(legacyM0);
  assert.equal(norm.engine_mode, 'M0');
  assert.equal(norm.camera_health, 'CAMERA_NORMAL');
  assert.equal(norm.active_alert_level, 'NORMAL');
  assert.equal(norm.current_risk_score, 0);
  assert.equal(norm.is_simulated, false);
});
