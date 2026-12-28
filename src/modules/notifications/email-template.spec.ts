import { esc, htmlToText, renderEmail } from './email-template';
import { renderBasicEmail } from './email-template.basic';

describe('email template', () => {
  it('escapes user-provided text', () => {
    expect(esc('<b>Bad & "quoted"</b>')).toBe(
      '&lt;b&gt;Bad &amp; &quot;quoted&quot;&lt;/b&gt;',
    );
  });

  it('renders heading, paragraphs, button, logo and a plain-text version', () => {
    const { html, text } = renderEmail(
      {
        preheader: 'Preview line',
        heading: 'Welcome aboard, Tobi',
        paragraphs: ['<strong>Liberty Schools</strong> added you as a driver.'],
        button: {
          label: 'Set up my account',
          url: 'https://app.example/driver-invitations/abc',
        },
        note: 'The link works once.',
      },
      'https://app.example/',
    );
    expect(html).toContain('https://app.example/email/ajo-logo-color.png');
    expect(html).toContain('Welcome aboard, Tobi');
    expect(html).toContain('href="https://app.example/driver-invitations/abc"');
    expect(html).toContain('Preview line');
    expect(text).toContain('Welcome aboard, Tobi');
    expect(text).toContain('Liberty Schools added you as a driver.');
    expect(text).toContain(
      'Set up my account: https://app.example/driver-invitations/abc',
    );
    expect(text).not.toMatch(/<[a-z]/i);
  });

  it('escapes the heading and button (they come from data such as names)', () => {
    const { html } = renderEmail(
      {
        preheader: 'x',
        heading: 'Hi <script>',
        paragraphs: [],
        button: { label: 'Go', url: 'https://a.b/?q="x"' },
      },
      'https://a.b',
    );
    expect(html).not.toContain('<script>');
    expect(html).toContain('Hi &lt;script&gt;');
    expect(html).toContain('href="https://a.b/?q=&quot;x&quot;"');
  });

  it('turns simple HTML into readable text', () => {
    expect(htmlToText('<p>One &amp; two</p><p>Three</p>')).toBe(
      'One & two\nThree',
    );
  });

  it('shows the illustrated banner for the email type', () => {
    const { html } = renderEmail(
      {
        preheader: 'x',
        heading: 'Welcome',
        paragraphs: [],
        banner: 'driver',
        eyebrow: 'Driver invite',
      },
      'https://app.example',
    );
    expect(html).toContain('https://app.example/email/banners/driver.png');
    expect(html).toContain('Driver invite');
  });

  it('keeps the basic design available (EMAIL_DESIGN=basic)', () => {
    const { html, text } = renderBasicEmail(
      {
        preheader: 'x',
        heading: 'Plain <b>',
        paragraphs: ['Hello'],
        banner: 'driver',
        button: { label: 'Go', url: 'https://a.b' },
      },
      'https://a.b',
    );
    expect(html).toContain('https://a.b/email/ajo-logo.png');
    expect(html).not.toContain('/email/banners/');
    expect(html).toContain('Plain &lt;b&gt;');
    expect(text).toContain('Go: https://a.b');
  });
});
