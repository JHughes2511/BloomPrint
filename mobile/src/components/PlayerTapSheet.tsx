/**
 * "Tap {name}" — the coach picks the player out of a frame of their film.
 *
 * Opened while player film is analysed clip by clip (the job says
 * job:tapPlayer:<round>), from the evaluation page or from the notification
 * if the coach has left it. Every person found is boxed; tapping a box is the
 * answer, "Not in this frame" skips it. From one tap the app learns how the
 * player looks and follows them through the rest of the film itself
 * (video_vision/tracking.py). A second round, if any, asks only about clips
 * it could not settle.
 */
import React, { useEffect, useRef, useState } from 'react';
import { View, Text, TouchableOpacity, Image, ScrollView, ActivityIndicator, LayoutChangeEvent } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useTranslation } from 'react-i18next';
import Sheet from './Sheet';
import { evalsAPI } from '../api/client';
import { useTheme } from '../theme/ThemeProvider';
import { ThemeTokens } from '../theme/tokens';
import { fonts } from '../theme/typography';
import { sheetCap } from '../responsive/modalSizes';

function Frame({ f, onPick, t }: { f: any; onPick: (box: number | null) => void; t: ThemeTokens }) {
  const [w, setW] = useState(0);
  const h = w * 9 / 16;
  const picked = f.answer;
  return (
    <View onLayout={(e: LayoutChangeEvent) => setW(e.nativeEvent.layout.width)}
      style={{ width: '100%', aspectRatio: 16 / 9, borderRadius: 10, overflow: 'hidden', backgroundColor: t.chip }}>
      {f.image ? <Image source={{ uri: f.image }} style={{ width: '100%', height: '100%' }} resizeMode="stretch" /> : null}
      {w > 0 && (f.boxes || []).map((b: number[], i: number) => {
        const on = picked === i + 1;
        return (
          <TouchableOpacity key={i} onPress={() => onPick(i + 1)} disabled={picked != null}
            accessibilityLabel={`${i + 1}`}
            style={{
              position: 'absolute', left: b[0] * w, top: b[1] * h,
              width: Math.max((b[2] - b[0]) * w, 18), height: Math.max((b[3] - b[1]) * h, 24),
              borderWidth: on ? 3 : 1.5, borderRadius: 4,
              borderColor: on ? t.accent : picked != null ? 'rgba(255,255,255,0.25)' : 'rgba(255,255,255,0.85)',
              backgroundColor: on ? 'rgba(255,200,0,0.18)' : 'transparent',
            }} />
        );
      })}
    </View>
  );
}

export default function PlayerTapSheet({ jobId, playerName, onClose }: { jobId: number | null; playerName: string; onClose: () => void }) {
  const { t } = useTheme();
  const { t: tr } = useTranslation();
  const s = makeStyles(t);
  const [frames, setFrames] = useState<any[] | null>(null);

  useEffect(() => {
    if (!jobId) return;
    setFrames(null);
    evalsAPI.taps(jobId).then(setFrames).catch(() => setFrames([]));
  }, [jobId]);

  const pending = useRef<Promise<any>[]>([]);
  const pick = (f: any, box: number | null) => {
    setFrames(prev => prev && prev.map(x => (x.id === f.id ? { ...x, answer: box ?? 0 } : x)));
    pending.current.push(evalsAPI.answerTap(f.id, box).catch(() => {}));
  };
  const open = (frames ?? []).filter(f => f.answer == null);
  useEffect(() => {
    if (frames && frames.length && !open.length) { const tm = setTimeout(onClose, 600); return () => clearTimeout(tm); }
  }, [frames]);
  const done = () => {
    const id = jobId;
    onClose();
    if (id) Promise.all(pending.current).then(() => evalsAPI.tapsDone(id)).catch(() => {});
  };
  const second = !!frames?.length && frames[0].round > 1;

  return (
    <Sheet visible={!!jobId} transparent animationType="fade" onRequestClose={done}>
      <View style={s.overlay}>
        <View style={s.sheet}>
          <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 8 }}>
            <View style={{ flex: 1 }}>
              <Text style={s.title}>{tr('playerTap.title', { name: playerName })}</Text>
              <Text style={s.hint}>{second ? tr('playerTap.hintAgain', { name: playerName }) : tr('playerTap.hint', { name: playerName })}</Text>
            </View>
            <TouchableOpacity onPress={done}><Ionicons name="close" size={22} color={t.muted} /></TouchableOpacity>
          </View>
          {!frames ? <ActivityIndicator color={t.accent} style={{ marginVertical: 24 }} /> : !frames.length ? (
            <Text style={[s.hint, { marginVertical: 16 }]}>{tr('playerTap.nothing')}</Text>
          ) : (
            <ScrollView style={{ maxHeight: 560 }} contentContainerStyle={{ gap: 14 }}>
              {frames.map(f => (
                <View key={f.id} style={[s.card, f.answer != null && { opacity: 0.6 }]}>
                  <Frame f={f} t={t} onPick={box => pick(f, box)} />
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                    <Text style={[s.meta, { flex: 1 }]}>
                      {f.clip ? tr('playerTap.clip', { n: f.clip }) : ''}
                      {f.answer != null ? ` · ${f.answer > 0 ? tr('playerTap.got') : tr('playerTap.notHere')}` : ''}
                    </Text>
                    {f.answer == null && (
                      <TouchableOpacity style={[s.btn, { borderWidth: 1, borderColor: t.line }]} onPress={() => pick(f, null)}>
                        <Text style={{ color: t.inkSoft, fontFamily: fonts[700], fontSize: 13 }}>{tr('playerTap.notInFrame')}</Text>
                      </TouchableOpacity>
                    )}
                  </View>
                </View>
              ))}
            </ScrollView>
          )}
          <TouchableOpacity style={[s.done, { backgroundColor: t.chip }]} onPress={done}>
            <Text style={{ color: t.ink, fontFamily: fonts[800] }}>
              {open.length && frames?.length ? tr('playerTap.doneSkip', { count: open.length }) : tr('playerTap.done')}
            </Text>
          </TouchableOpacity>
        </View>
      </View>
    </Sheet>
  );
}

const makeStyles = (t: ThemeTokens) => ({
  overlay: { flex: 1, backgroundColor: t.scrim, justifyContent: 'center' as const, padding: 16 },
  sheet: { backgroundColor: t.sheet, borderRadius: 18, padding: 18, borderWidth: 1, borderColor: t.cardBorder, ...sheetCap(820) },
  title: { color: t.ink, fontSize: 17, fontFamily: fonts[800] },
  hint: { color: t.muted, fontSize: 12.5, marginTop: 4, marginBottom: 12 },
  card: { gap: 8, borderWidth: 1, borderColor: t.cardBorder, borderRadius: 12, padding: 8, backgroundColor: t.card },
  meta: { color: t.muted, fontSize: 12 },
  btn: { borderRadius: 10, paddingVertical: 7, paddingHorizontal: 12, alignItems: 'center' as const },
  done: { marginTop: 12, borderRadius: 12, paddingVertical: 12, alignItems: 'center' as const },
});
