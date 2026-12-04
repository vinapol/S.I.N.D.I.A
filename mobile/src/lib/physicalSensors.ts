// Palier 1 iPhone : capteurs → POST /world/physical/sensors, par lots.
//
// Opt-in : rien n'est lu tant que `enabled` est faux. L'accéléromètre tourne
// à 10 Hz (nécessaire pour reconnaître des pas), le reste plus lentement, et
// un seul lot part toutes les FLUSH_MS. Le backend ne garde que des faits
// résumés (immobile, en marche, orientation, étage, lieu), pas le flux brut.
// Uniquement au premier plan : pas de collecte en arrière-plan.

import { useEffect, useRef, useState } from 'react';
import { Accelerometer, Barometer, Gyroscope, Magnetometer } from 'expo-sensors';
import * as Location from 'expo-location';
import {
  postPhysicalSensors,
  type PhysicalContradiction,
  type PhysicalFact,
  type SensorBatch,
} from '../../lib/client';

const FLUSH_MS = 5000;
const ACCEL_MS = 100;
const GYRO_MS = 200;
const SLOW_MS = 1000;
const MAX_PER_SENSOR = 120; // borne mémoire si le réseau tombe

type Xyz = { t: number; x: number; y: number; z: number };

export type PhysicalSensorsState = {
  facts: PhysicalFact[];
  contradictions: PhysicalContradiction[];
  sent: number;
  lastSentAt: number | null;
  gps: 'off' | 'on' | 'refusé';
  error: string;
};

const now = () => Date.now() / 1000;

function push<T>(buf: T[], v: T) {
  buf.push(v);
  if (buf.length > MAX_PER_SENSOR) buf.splice(0, buf.length - MAX_PER_SENSOR);
}

export function usePhysicalSensors(enabled: boolean, opts: { withGps?: boolean } = {}) {
  const withGps = opts.withGps ?? true;
  const [state, setState] = useState<PhysicalSensorsState>({
    facts: [], contradictions: [], sent: 0, lastSentAt: null, gps: 'off', error: '',
  });
  const buf = useRef({
    accelerometer: [] as Xyz[],
    gyroscope: [] as Xyz[],
    magnetometer: [] as Xyz[],
    barometer: [] as { t: number; pressure_hpa: number; relative_altitude_m: number | null }[],
    location: [] as { t: number; lat: number; lon: number; accuracy_m: number | null; speed_ms: number | null }[],
  });

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    const subs: { remove: () => void }[] = [];
    const b = buf.current;
    let flushId: ReturnType<typeof setInterval> | null = null;
    let inFlight = false;

    async function start() {
      try {
        const perm = await Accelerometer.requestPermissionsAsync();
        if (!perm.granted) throw new Error('mouvement refusé dans les réglages iOS');
      } catch (e) {
        if (!cancelled) setState((s) => ({ ...s, error: e instanceof Error ? e.message : 'IMU indisponible' }));
        return;
      }
      if (cancelled) return;
      Accelerometer.setUpdateInterval(ACCEL_MS);
      subs.push(Accelerometer.addListener((d) => push(b.accelerometer, { t: now(), x: d.x, y: d.y, z: d.z })));
      if (await Gyroscope.isAvailableAsync().catch(() => false)) {
        Gyroscope.setUpdateInterval(GYRO_MS);
        subs.push(Gyroscope.addListener((d) => push(b.gyroscope, { t: now(), x: d.x, y: d.y, z: d.z })));
      }
      if (await Magnetometer.isAvailableAsync().catch(() => false)) {
        Magnetometer.setUpdateInterval(SLOW_MS);
        subs.push(Magnetometer.addListener((d) => push(b.magnetometer, { t: now(), x: d.x, y: d.y, z: d.z })));
      }
      if (await Barometer.isAvailableAsync().catch(() => false)) {
        Barometer.setUpdateInterval(SLOW_MS);
        subs.push(Barometer.addListener((d) => push(b.barometer, {
          t: now(), pressure_hpa: d.pressure, relative_altitude_m: d.relativeAltitude ?? null,
        })));
      }
      if (withGps) {
        try {
          const p = await Location.requestForegroundPermissionsAsync();
          if (cancelled) return;
          if (p.granted) {
            const sub = await Location.watchPositionAsync(
              { accuracy: Location.Accuracy.Balanced, timeInterval: 10000, distanceInterval: 10 },
              (loc) => push(b.location, {
                t: loc.timestamp / 1000,
                lat: loc.coords.latitude,
                lon: loc.coords.longitude,
                accuracy_m: loc.coords.accuracy ?? null,
                speed_ms: loc.coords.speed ?? null,
              }),
            );
            if (cancelled) sub.remove(); else subs.push(sub);
            setState((s) => ({ ...s, gps: 'on' }));
          } else {
            setState((s) => ({ ...s, gps: 'refusé' }));
          }
        } catch {
          setState((s) => ({ ...s, gps: 'refusé' }));
        }
      }

      flushId = setInterval(() => {
        if (cancelled || inFlight) return;
        const batch: SensorBatch = {
          device: 'iphone',
          accel_unit: 'g',
          samples: {
            accelerometer: b.accelerometer.splice(0),
            gyroscope: b.gyroscope.splice(0),
            magnetometer: b.magnetometer.splice(0),
            barometer: b.barometer.splice(0),
            location: b.location.splice(0),
          },
        };
        const n = Object.values(batch.samples).reduce((acc, rows) => acc + (rows?.length ?? 0), 0);
        if (!n) return;
        inFlight = true;
        postPhysicalSensors(batch)
          .then((out) => {
            if (cancelled) return;
            setState((s) => ({
              ...s,
              facts: out.facts,
              contradictions: out.contradictions,
              sent: s.sent + 1,
              lastSentAt: Date.now(),
              error: '',
            }));
          })
          .catch((e) => {
            if (!cancelled) setState((s) => ({ ...s, error: e instanceof Error ? e.message : 'envoi échoué' }));
          })
          .finally(() => { inFlight = false; });
      }, FLUSH_MS);
    }
    void start();

    return () => {
      cancelled = true;
      subs.forEach((s) => s.remove());
      if (flushId) clearInterval(flushId);
      b.accelerometer = []; b.gyroscope = []; b.magnetometer = []; b.barometer = []; b.location = [];
      setState((s) => ({ ...s, gps: 'off' }));
    };
  }, [enabled, withGps]);

  return state;
}
