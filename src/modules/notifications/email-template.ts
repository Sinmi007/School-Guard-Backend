/**
 * The Àjò email layout ("product card" design, the default).
 *
 * A deep navy header with the white logo and a quiet label, holding a
 * frosted card built in HTML (like a card in the app) that shows the subject
 * of the email: a school, a child, a route, with a status chip. Below it a
 * white body: heading, short text, a product shot (real app screen in a phone
 * or browser frame), detail rows, numbered steps, a callout, one navy button,
 * then a light footer.
 *
 * The plainer v1 layout is kept in email-template.basic.ts (EMAIL_DESIGN=basic).
 * Table-based with inline styles so it renders the same in Gmail, Outlook and
 * phone mail apps. Also produces a plain-text version.
 *
 * Pass user-provided values through esc() before putting them in HTML fields
 * (paragraphs, steps, callout, note). Card, details, heading and intro are
 * plain text and escaped here.
 */

const NAVY = '#0B2D5B';
const NAVY_DEEP = '#081F40';
const YELLOW = '#FFC107';
const TEXT = '#334155';
const MUTED = '#64748B';
const LINE = '#E7ECF3';
const FONT = "'Segoe UI', Roboto, Helvetica, Arial, sans-serif";

export type StatusTone = 'green' | 'yellow' | 'red' | 'blue';
const TONES: Record<StatusTone, { dot: string; bg: string; text: string }> = {
  green: { dot: '#34D399', bg: 'rgba(52,211,153,0.16)', text: '#A7F3D0' },
  yellow: { dot: YELLOW, bg: 'rgba(255,193,7,0.16)', text: '#FDE68A' },
  red: { dot: '#F87171', bg: 'rgba(248,113,113,0.16)', text: '#FECACA' },
  blue: { dot: '#7DB3FF', bg: 'rgba(125,179,255,0.16)', text: '#CFE2FF' },
};

/** The card shown in the navy header (all plain text). */
export interface EmailCard {
  /** Small caps label, e.g. "Driver account". */
  label: string;
  /** The main thing, e.g. the school's name. */
  title: string;
  subtitle?: string;
  status?: { text: string; tone: StatusTone };
  /** Label/value pairs along the bottom of the card. */
  rows?: { label: string; value: string }[];
}

export interface EmailContent {
  /** Inbox preview line (hidden in the body). */
  preheader: string;
  /** Quiet label in the header, e.g. "Driver invite". */
  eyebrow?: string;
  heading: string;
  /** One line under the heading (plain text). */
  intro?: string;
  card?: EmailCard;
  /** Product shot under the heading: a real Àjò screen in a device frame
      (frontend public/email/shots/<src>.jpg; made by assets/email/compose-shots.py). */
  image?: { src: 'parent' | 'driver' | 'school' | 'tower'; alt: string };
  /** Body paragraphs of trusted HTML: escape any user data with esc(). */
  paragraphs: string[];
  /** Label/value rows (plain text, escaped here). */
  details?: { label: string; value: string }[];
  /** Numbered steps (trusted HTML). */
  steps?: string[];
  /** Highlighted box, e.g. a rejection reason (trusted HTML). */
  callout?: string;
  button?: { label: string; url: string };
  /** Small print under the button (trusted HTML). */
  note?: string;
}

/** Escapes text for safe use inside HTML. */
export function esc(value: string | number | null | undefined): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/** HTML → readable plain text (for the text/plain part). */
export function htmlToText(html: string): string {
  return html
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(p|li|div)>/gi, '\n')
    .replace(/<li[^>]*>/gi, '• ')
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, '&')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function renderCard(card: EmailCard): string {
  const tone = card.status ? TONES[card.status.tone] : null;
  const rows = card.rows?.length
    ? `<tr><td colspan="2" style="padding-top:18px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-top:1px solid rgba(255,255,255,0.12);">
          <tr>${card.rows
            .map(
              (r) => `<td valign="top" style="padding-top:14px;">
              <div style="font:600 10px/1.3 ${FONT};letter-spacing:0.08em;text-transform:uppercase;color:#8FA6C8;">${esc(r.label)}</div>
              <div style="margin-top:4px;font:700 14px/1.35 ${FONT};color:#ffffff;">${esc(r.value)}</div>
            </td>`,
            )
            .join('')}</tr>
        </table>
      </td></tr>`
    : '';
  return `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:24px;background:rgba(255,255,255,0.07);border:1px solid rgba(255,255,255,0.14);border-radius:16px;">
    <tr><td style="padding:20px 22px;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr>
          <td valign="top" style="font:600 10px/1.3 ${FONT};letter-spacing:0.1em;text-transform:uppercase;color:#8FA6C8;">${esc(card.label)}</td>
          ${
            tone
              ? `<td valign="top" align="right"><span style="display:inline-block;padding:5px 10px;border-radius:999px;background:${tone.bg};font:600 12px/1 ${FONT};color:${tone.text};white-space:nowrap;"><span style="color:${tone.dot};">●</span>&nbsp;${esc(card.status!.text)}</span></td>`
              : ''
          }
        </tr>
        <tr><td colspan="2" style="padding-top:10px;font:700 22px/1.25 ${FONT};color:#ffffff;">${esc(card.title)}</td></tr>
        ${card.subtitle ? `<tr><td colspan="2" style="padding-top:4px;font:400 14px/1.45 ${FONT};color:#B8C7DD;">${esc(card.subtitle)}</td></tr>` : ''}
        ${rows}
      </table>
    </td></tr>
  </table>`;
}

export function renderEmail(
  c: EmailContent,
  appBaseUrl: string,
): { html: string; text: string } {
  const base = appBaseUrl.replace(/\/+$/, '');
  const logoWhite = `${base}/email/ajo-logo-white.png`;
  const logoColor = `${base}/email/ajo-logo-color.png`;
  const p = (html: string) =>
    `<p style="margin:0 0 16px;font:400 16px/1.65 ${FONT};color:${TEXT};">${html}</p>`;

  const header = `
    <tr><td style="background:${NAVY};background-image:linear-gradient(160deg,${NAVY} 0%,${NAVY_DEEP} 100%);border-radius:20px 20px 0 0;padding:28px 32px 32px;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr>
          <td valign="middle"><a href="${esc(base)}" target="_blank"><img src="${esc(logoWhite)}" width="112" alt="Àjò Safe Journey" style="display:block;border:0;width:112px;height:auto;"></a></td>
          ${c.eyebrow ? `<td valign="middle" align="right" style="font:600 11px/1 ${FONT};letter-spacing:0.12em;text-transform:uppercase;color:#8FA6C8;">${esc(c.eyebrow)}</td>` : ''}
        </tr>
      </table>
      ${c.card ? renderCard(c.card) : ''}
    </td></tr>`;

  const details = c.details?.length
    ? `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px 0 24px;border-top:1px solid ${LINE};">
        ${c.details
          .map(
            (d) => `<tr>
          <td style="padding:13px 0;border-bottom:1px solid ${LINE};font:400 14px/1.4 ${FONT};color:${MUTED};">${esc(d.label)}</td>
          <td align="right" style="padding:13px 0;border-bottom:1px solid ${LINE};font:600 14px/1.4 ${FONT};color:${NAVY};">${esc(d.value)}</td>
        </tr>`,
          )
          .join('')}
      </table>`
    : '';

  const steps = c.steps?.length
    ? `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px 0 24px;">
        ${c.steps
          .map(
            (s, i) => `<tr>
          <td valign="top" width="36" style="padding:0 0 14px;"><div style="width:24px;height:24px;border-radius:999px;border:1.5px solid ${NAVY};text-align:center;font:700 12px/24px ${FONT};color:${NAVY};">${i + 1}</div></td>
          <td valign="top" style="padding:2px 0 14px;font:400 15px/1.55 ${FONT};color:${TEXT};">${s}</td>
        </tr>`,
          )
          .join('')}
      </table>`
    : '';

  const callout = c.callout
    ? `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px 0 24px;">
        <tr><td style="background:#FFFBEB;border-left:3px solid ${YELLOW};border-radius:8px;padding:14px 16px;font:400 15px/1.6 ${FONT};color:${TEXT};">${c.callout}</td></tr>
      </table>`
    : '';

  const button = c.button
    ? `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 16px;">
        <tr><td align="center" bgcolor="${NAVY}" style="border-radius:12px;">
          <a href="${esc(c.button.url)}" target="_blank" style="display:block;padding:15px 24px;font:700 15px/1.2 ${FONT};color:#ffffff;text-decoration:none;border-radius:12px;">${esc(c.button.label)}</a>
        </td></tr>
      </table>
      <p style="margin:0;font:400 12px/1.5 ${FONT};color:${MUTED};text-align:center;">Or paste this link into your browser:<br><a href="${esc(c.button.url)}" style="color:${MUTED};word-break:break-all;">${esc(c.button.url)}</a></p>`
    : '';

  const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light only">
<meta name="supported-color-schemes" content="light">
<title>${esc(c.heading)}</title>
</head>
<body style="margin:0;padding:0;background:#EEF1F5;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">${esc(c.preheader)}&#8203;&nbsp;&#8203;&nbsp;&#8203;&nbsp;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#EEF1F5;">
  <tr><td align="center" style="padding:28px 12px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;background:#ffffff;border-radius:20px;">
      ${header}
      <tr><td style="padding:32px 32px 28px;">
        <h1 style="margin:0;font:700 26px/1.3 ${FONT};color:${NAVY};letter-spacing:-0.01em;">${esc(c.heading)}</h1>
        ${c.intro ? `<p style="margin:8px 0 0;font:400 16px/1.55 ${FONT};color:${MUTED};">${esc(c.intro)}</p>` : ''}
        <div style="height:24px;line-height:24px;">&nbsp;</div>
        ${
          c.image
            ? `<img src="${esc(`${base}/email/shots/${c.image.src}.jpg`)}" width="536" alt="${esc(c.image.alt)}" style="display:block;border:0;width:100%;max-width:536px;height:auto;border-radius:14px;border:1px solid ${LINE};margin:0 0 24px;">`
            : ''
        }
        ${c.paragraphs.map(p).join('\n')}
        ${details}
        ${steps}
        ${callout}
        ${button}
        ${c.note ? `<p style="margin:20px 0 0;padding-top:16px;border-top:1px solid ${LINE};font:400 13px/1.55 ${FONT};color:${MUTED};">${c.note}</p>` : ''}
      </td></tr>
      <tr><td style="background:#F7F9FC;border-top:1px solid ${LINE};border-radius:0 0 20px 20px;padding:22px 32px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
          <tr>
            <td valign="middle"><img src="${esc(logoColor)}" width="84" alt="Àjò" style="display:block;border:0;width:84px;height:auto;"></td>
            <td valign="middle" align="right" style="font:600 13px/1.4 ${FONT};"><a href="${esc(base)}" target="_blank" style="color:${NAVY};text-decoration:none;">Open Àjò →</a></td>
          </tr>
          <tr><td colspan="2" style="padding-top:12px;font:400 12px/1.6 ${FONT};color:${MUTED};">
            Safe school journeys for Nigerian schools. You’re getting this email because of your Àjò account or an invitation from a school.
          </td></tr>
        </table>
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>`;

  const card = c.card
    ? [
        `${c.card.label}: ${c.card.title}${c.card.status ? ` (${c.card.status.text})` : ''}`,
        ...(c.card.subtitle ? [c.card.subtitle] : []),
        ...(c.card.rows ?? []).map((r) => `${r.label}: ${r.value}`),
        '',
      ]
    : [];
  const text = [
    c.heading,
    ...(c.intro ? [c.intro] : []),
    '',
    ...card,
    ...c.paragraphs.flatMap((x) => [htmlToText(x), '']),
    ...(c.details?.length
      ? [...c.details.map((d) => `${d.label}: ${d.value}`), '']
      : []),
    ...(c.steps?.length
      ? [...c.steps.map((s, i) => `${i + 1}. ${htmlToText(s)}`), '']
      : []),
    ...(c.callout ? [htmlToText(c.callout), ''] : []),
    ...(c.button ? [`${c.button.label}: ${c.button.url}`, ''] : []),
    ...(c.note ? [htmlToText(c.note), ''] : []),
    '—',
    'Àjò · Safe school journeys',
    base,
  ].join('\n');

  return { html, text };
}
