import { QRCodeSVG } from "qrcode.react";
import type { Strings } from "../shared/i18n";

/** The link holds the ticket number and nothing else: no name, no session, no secret (docs/DECISIONS.md #112). */
export const trackLink = (ticketId: string, origin = window.location.origin) => `${origin}/citizen?track=${encodeURIComponent(ticketId)}`;

export default function TrackQr({ ticketId, t }: { ticketId: string; t: Strings }) {
  return (
    <figure className="flex items-center gap-4 text-left" data-testid="track-qr">
      {/* Always dark on white, in the dark theme too: phone cameras read it best that way. */}
      <span className="shrink-0 rounded-lg bg-white p-2">
        <QRCodeSVG value={trackLink(ticketId)} size={104} level="M" bgColor="#ffffff" fgColor="#0f172a" title={ticketId} />
      </span>
      <figcaption className="text-sm text-muted">{t.qrNote}</figcaption>
    </figure>
  );
}
