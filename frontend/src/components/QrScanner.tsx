import { useEffect, useRef, useState } from 'react';
import jsQR from 'jsqr';
import { Camera, Keyboard } from 'lucide-react';
import { Button, Textarea } from './ui';

/**
 * Camera QR scanner (jsQR) with a paste fallback for devices without a camera.
 * ``onResult`` is called once per distinct code; the parent decides what to do.
 */
export default function QrScanner({ onResult, paused = false, label = 'Point the camera at the QR code' }: {
  onResult: (text: string) => void; paused?: boolean; label?: string;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const lastRef = useRef<{ text: string; at: number } | null>(null);
  const onResultRef = useRef(onResult);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [manual, setManual] = useState(false);
  const [text, setText] = useState('');

  useEffect(() => {
    onResultRef.current = onResult;
  }, [onResult]);

  useEffect(() => {
    if (paused || manual) return;
    let stream: MediaStream | null = null;
    let frame = 0;
    let cancelled = false;

    const tick = () => {
      if (cancelled) return;
      const video = videoRef.current;
      const canvas = canvasRef.current;
      if (video && canvas && video.readyState === video.HAVE_ENOUGH_DATA) {
        const w = video.videoWidth;
        const h = video.videoHeight;
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        if (ctx) {
          ctx.drawImage(video, 0, 0, w, h);
          const img = ctx.getImageData(0, 0, w, h);
          const code = jsQR(img.data, w, h, { inversionAttempts: 'dontInvert' });
          if (code?.data) {
            const now = Date.now();
            const last = lastRef.current;
            if (!last || last.text !== code.data || now - last.at > 4000) {
              lastRef.current = { text: code.data, at: now };
              onResultRef.current(code.data);
            }
          }
        }
      }
      frame = requestAnimationFrame(tick);
    };

    if (!navigator.mediaDevices?.getUserMedia) {
      Promise.resolve().then(() => setCameraError('This browser cannot open the camera. Paste the code instead.'));
      return;
    }
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: 'environment' }, audio: false })
      .then((s) => {
        if (cancelled) {
          s.getTracks().forEach((t) => t.stop());
          return;
        }
        stream = s;
        setCameraError(null);
        if (videoRef.current) {
          videoRef.current.srcObject = s;
          void videoRef.current.play().catch(() => undefined);
        }
        frame = requestAnimationFrame(tick);
      })
      .catch(() => {
        if (!cancelled) setCameraError('Camera access was blocked or no camera was found. Allow camera access, or paste the code.');
      });

    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [paused, manual]);

  if (manual || cameraError) {
    return (
      <div className="space-y-3">
        {cameraError && !manual && <p className="text-sm text-[#94600a]">{cameraError}</p>}
        <Textarea
          rows={3}
          placeholder="Paste the QR code text (starts with TR1.)"
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label="QR code text"
        />
        <div className="flex flex-wrap gap-2">
          <Button disabled={!text.trim() || paused} onClick={() => onResultRef.current(text.trim())}>Use this code</Button>
          {!cameraError && (
            <Button variant="secondary" onClick={() => setManual(false)}>
              <Camera className="h-4 w-4" /> Use camera
            </Button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="relative mx-auto aspect-square w-full max-w-sm overflow-hidden rounded-2xl bg-[#0b1530]">
        <video ref={videoRef} className="h-full w-full object-cover" muted playsInline aria-label={label} />
        <div className="pointer-events-none absolute inset-6 rounded-xl border-2 border-white/70" />
        {!paused && <div className="animate-scan-laser-sweep" />}
        <canvas ref={canvasRef} className="hidden" />
      </div>
      <p className="text-center text-xs text-[#6e7a91]">{label}</p>
      <div className="text-center">
        <Button variant="ghost" size="sm" onClick={() => setManual(true)}>
          <Keyboard className="h-4 w-4" /> Enter code manually
        </Button>
      </div>
    </div>
  );
}
