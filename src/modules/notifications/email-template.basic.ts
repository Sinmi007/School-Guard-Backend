/**
 * BASIC email design (v1), kept so we can switch back: set EMAIL_DESIGN=basic.
 * White card on a grey page, logo above it, heading, paragraphs, one navy
 * button, small footer. Uses the same EmailContent as the rich design
 * (it ignores eyebrow, icon, intro, banner, details and steps).
 */
import { esc, htmlToText, type EmailContent } from './email-template';

const NAVY = '#0B2D5B';
const YELLOW = '#FFC107';
const TEXT = '#334155';
const MUTED = '#64748B';
const FONT = "'Segoe UI', Roboto, Helvetica, Arial, sans-serif";

export function renderBasicEmail(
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
      <p style="margin:0 0 16px;font:400 12px/1.5 ${FONT};color:${MUTED};">If the button doesnâ€™t work, copy this link into your browser:<br><a href="${esc(c.button.url)}" style="color:${NAVY};word-break:break-all;">${esc(c.button.url)}</a></p>`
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
        <a href="${esc(base)}" target="_blank"><img src="${esc(logo)}" width="170" alt="Ã€jÃ² Safe Journey" style="display:block;border:0;width:170px;height:auto;"></a>
      </td></tr>
      <tr><td style="background:#ffffff;border-radius:16px;padding:32px 28px;border-top:4px solid ${YELLOW};">
        <h1 style="margin:0 0 16px;font:700 22px/1.3 ${FONT};color:${NAVY};">${esc(c.heading)}</h1>
        ${c.paragraphs.map(p).join('\n')}
        ${callout}
        ${button}
        ${c.note ? `<p style="margin:0;font:400 13px/1.5 ${FONT};color:${MUTED};">${c.note}</p>` : ''}
      </td></tr>
      <tr><td style="padding:20px 4px 0;font:400 12px/1.6 ${FONT};color:${MUTED};">
        Ã€jÃ² Â· Safe school journeys for Nigerian schools<br>
        Youâ€™re receiving this because of your account or a schoolâ€™s invitation on <a href="${esc(base)}" style="color:${MUTED};">Ã€jÃ²</a>.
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
    'â€”',
    'Ã€jÃ² Â· Safe school journeys',
    base,
  ].join('\n');

  return { html, text };
}
