/**
 * The Àjò email layout: logo, white card, heading, paragraphs, one action
 * button, footer. Table-based with inline styles so it renders the same in
 * Gmail, Outlook and phone mail apps. Also produces a plain-text version.
 *
 * Pass user-provided values through esc() before putting them in `paragraphs`.
 */

const NAVY = '#0B2D5B';
const YELLOW = '#FFC107';
const TEXT = '#334155';
const MUTED = '#64748B';
const FONT = "'Segoe UI', Roboto, Helvetica, Arial, sans-serif";

export interface EmailContent {
  /** Inbox preview line (hidden in the body). */
  preheader: string;
  heading: string;
  /** Paragraphs of trusted HTML: escape any user data with esc(). */
  paragraphs: string[];
  /** Highlighted box, e.g. a rejection reason (trusted HTML). */
  callout?: string;
  button?: { label: string; url: string };
  /** Small print under the button, e.g. "This link works once." (trusted HTML) */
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

export function renderEmail(
  c: EmailContent,
  appBaseUrl: string,
): { html: string; text: string } {
  const base = appBaseUrl.replace(/\/+$/, '');
  const logo = `${base}/email/ajo-logo.png`;
  const p = (html: string) =>
    `<p style="margin:0 0 16px;font:400 15px/1.6 ${FONT};color:${TEXT};">${html}</p>`;

  const button = c.button
    ? `<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 20px;">
        <tr><td align="center" bgcolor="${NAVY}" style="border-radius:12px;">
          <a href="${esc(c.button.url)}" target="_blank" style="display:inline-block;padding:14px 28px;font:700 15px/1 ${FONT};color:#ffffff;text-decoration:none;border-radius:12px;">${esc(c.button.label)}</a>
        </td></tr>
      </table>
      <p style="margin:0 0 16px;font:400 12px/1.5 ${FONT};color:${MUTED};">If the button doesn’t work, copy this link into your browser:<br><a href="${esc(c.button.url)}" style="color:${NAVY};word-break:break-all;">${esc(c.button.url)}</a></p>`
    : '';

  const callout = c.callout
    ? `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 20px;">
        <tr><td style="background:#FFF8E1;border-left:4px solid ${YELLOW};border-radius:8px;padding:14px 16px;font:400 14px/1.6 ${FONT};color:${TEXT};">${c.callout}</td></tr>
      </table>`
    : '';

  const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light only">
<title>${esc(c.heading)}</title>
</head>
<body style="margin:0;padding:0;background:#F1F5F9;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">${esc(c.preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#F1F5F9;">
  <tr><td align="center" style="padding:32px 16px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px;">
      <tr><td style="padding:0 4px 20px;">
        <a href="${esc(base)}" target="_blank"><img src="${esc(logo)}" width="170" alt="Àjò Safe Journey" style="display:block;border:0;width:170px;height:auto;"></a>
      </td></tr>
      <tr><td style="background:#ffffff;border-radius:16px;padding:32px 28px;border-top:4px solid ${YELLOW};">
        <h1 style="margin:0 0 16px;font:700 22px/1.3 ${FONT};color:${NAVY};">${esc(c.heading)}</h1>
        ${c.paragraphs.map(p).join('\n')}
        ${callout}
        ${button}
        ${c.note ? `<p style="margin:0;font:400 13px/1.5 ${FONT};color:${MUTED};">${c.note}</p>` : ''}
      </td></tr>
      <tr><td style="padding:20px 4px 0;font:400 12px/1.6 ${FONT};color:${MUTED};">
        Àjò · Safe school journeys for Nigerian schools<br>
        You’re receiving this because of your account or a school’s invitation on <a href="${esc(base)}" style="color:${MUTED};">Àjò</a>.
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>`;

  const text = [
    c.heading,
    '',
    ...c.paragraphs.flatMap((x) => [htmlToText(x), '']),
    ...(c.callout ? [htmlToText(c.callout), ''] : []),
    ...(c.button ? [`${c.button.label}: ${c.button.url}`, ''] : []),
    ...(c.note ? [htmlToText(c.note), ''] : []),
    '—',
    'Àjò · Safe school journeys',
    base,
  ].join('\n');

  return { html, text };
}
