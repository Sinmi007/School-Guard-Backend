/**
 * The Àjò email layout (rich design). White header with the logo and a yellow
 * label, an illustrated banner, a big heading and intro, then paragraphs,
 * detail rows, numbered steps, a highlighted callout, a full-width yellow
 * button and a navy footer. The previous, plainer design is kept in
 * email-template.basic.ts (EMAIL_DESIGN=basic).
 * Table-based with inline styles so it renders the same in Gmail, Outlook and
 * phone mail apps. Also produces a plain-text version.
 *
 * Pass user-provided values through esc() before putting them in HTML fields.
 */

const NAVY = '#0B2D5B';
const NAVY_2 = '#123E7A';
const YELLOW = '#FFC107';
const TEXT = '#334155';
const MUTED = '#64748B';
const PANEL = '#F4F7FB';
const FONT = "'Segoe UI', Roboto, Helvetica, Arial, sans-serif";

export interface EmailContent {
  /** Inbox preview line (hidden in the body). */
  preheader: string;
  /** Small label above the heading, e.g. "Driver invite". */
  eyebrow?: string;
  heading: string;
  /** One line under the heading in the hero panel (plain text). */
  intro?: string;
  /** Illustration under the header: a file in the frontend's public/email/banners/
      (source art: assets/email/banners.html). */
  banner?:
    | 'parent'
    | 'driver'
    | 'approved'
    | 'action'
    | 'manager'
    | 'review'
    | 'child'
    | 'account';
  /** Body paragraphs of trusted HTML: escape any user data with esc(). */
  paragraphs: string[];
  /** Label/value rows in a soft card (plain text, escaped here). */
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

export function renderEmail(
  c: EmailContent,
  appBaseUrl: string,
): { html: string; text: string } {
  const base = appBaseUrl.replace(/\/+$/, '');
  const logo = `${base}/email/ajo-logo-color.png`;
  const logoWhite = `${base}/email/ajo-logo-white.png`;
  const p = (html: string) =>
    `<p style="margin:0 0 16px;font:400 16px/1.65 ${FONT};color:${TEXT};">${html}</p>`;

  const hero = `
    <tr><td style="padding:24px 28px 18px;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr>
          <td valign="middle"><a href="${esc(base)}" target="_blank"><img src="${esc(logo)}" width="132" alt="Àjò Safe Journey" style="display:block;border:0;width:132px;height:auto;"></a></td>
          ${c.eyebrow ? `<td valign="middle" align="right"><span style="display:inline-block;padding:7px 12px;border-radius:999px;background:${YELLOW};font:800 11px/1 ${FONT};letter-spacing:0.08em;text-transform:uppercase;color:${NAVY};">${esc(c.eyebrow)}</span></td>` : ''}
        </tr>
      </table>
    </td></tr>
    ${c.banner ? `<tr><td style="padding:0 16px;"><img src="${esc(`${base}/email/banners/${c.banner}.png`)}" width="568" alt="" style="display:block;border:0;width:100%;max-width:568px;height:auto;border-radius:20px;"></td></tr>` : ''}
    <tr><td style="padding:28px 32px 0;">
      <h1 style="margin:0;font:800 28px/1.25 ${FONT};color:${NAVY};letter-spacing:-0.01em;">${esc(c.heading)}</h1>
      ${c.intro ? `<p style="margin:10px 0 0;font:400 17px/1.5 ${FONT};color:${MUTED};">${esc(c.intro)}</p>` : ''}
    </td></tr>`;

  const details = c.details?.length
    ? `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px 0 24px;background:${PANEL};border-radius:16px;">
        ${c.details
          .map(
            (d, i) => `<tr>
          <td style="padding:14px 18px;${i ? 'border-top:1px solid #E2E8F0;' : ''}font:400 14px/1.4 ${FONT};color:${MUTED};">${esc(d.label)}</td>
          <td align="right" style="padding:14px 18px;${i ? 'border-top:1px solid #E2E8F0;' : ''}font:700 14px/1.4 ${FONT};color:${NAVY};">${esc(d.value)}</td>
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
          <td valign="top" width="44" style="padding:0 0 14px;"><div style="width:32px;height:32px;line-height:32px;text-align:center;border-radius:10px;background:${NAVY};font:800 13px/32px ${FONT};color:${YELLOW};">${String(i + 1).padStart(2, '0')}</div></td>
          <td valign="top" style="padding:5px 0 14px;font:400 15px/1.55 ${FONT};color:${TEXT};">${s}</td>
        </tr>`,
          )
          .join('')}
      </table>`
    : '';

  const callout = c.callout
    ? `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px 0 24px;">
        <tr><td style="background:#FFF8E1;border-left:4px solid ${YELLOW};border-radius:12px;padding:16px 18px;font:400 15px/1.6 ${FONT};color:${TEXT};">${c.callout}</td></tr>
      </table>`
    : '';

  const button = c.button
    ? `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 18px;">
        <tr><td align="center" bgcolor="${YELLOW}" style="border-radius:14px;">
          <a href="${esc(c.button.url)}" target="_blank" style="display:block;padding:16px 24px;font:800 16px/1.2 ${FONT};color:${NAVY};text-decoration:none;border-radius:14px;">${esc(c.button.label)}</a>
        </td></tr>
      </table>
      <p style="margin:0 0 8px;font:400 12px/1.5 ${FONT};color:${MUTED};text-align:center;">Button not working? Paste this into your browser:<br><a href="${esc(c.button.url)}" style="color:${NAVY_2};word-break:break-all;">${esc(c.button.url)}</a></p>`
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
<body style="margin:0;padding:0;background:#E9EEF5;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">${esc(c.preheader)}&#8203;&nbsp;&#8203;&nbsp;&#8203;&nbsp;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#E9EEF5;">
  <tr><td align="center" style="padding:28px 12px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;background:#ffffff;border-radius:24px;">
      ${hero}
      <tr><td style="padding:24px 32px 28px;">
        ${c.paragraphs.map(p).join('\n')}
        ${details}
        ${steps}
        ${callout}
        ${button}
        ${c.note ? `<p style="margin:16px 0 0;padding-top:16px;border-top:1px solid #EEF2F7;font:400 13px/1.55 ${FONT};color:${MUTED};">${c.note}</p>` : ''}
      </td></tr>
      <tr><td style="background:${NAVY};border-radius:0 0 24px 24px;padding:24px 32px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
          <tr>
            <td valign="middle"><img src="${esc(logoWhite)}" width="96" alt="Àjò" style="display:block;border:0;width:96px;height:auto;"></td>
            <td valign="middle" align="right" style="font:600 13px/1.4 ${FONT};"><a href="${esc(base)}" target="_blank" style="color:${YELLOW};text-decoration:none;">Open Àjò →</a></td>
          </tr>
          <tr><td colspan="2" style="padding-top:14px;font:400 12px/1.6 ${FONT};color:#9FB3D1;">
            Safe school journeys for Nigerian schools.<br>
            You’re getting this email because of your Àjò account or an invitation from a school.
          </td></tr>
        </table>
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>`;

  const text = [
    ...(c.eyebrow ? [c.eyebrow.toUpperCase()] : []),
    c.heading,
    ...(c.intro ? [c.intro] : []),
    '',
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
