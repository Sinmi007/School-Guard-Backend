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

  it('shows the header card with its status, escaping its text', () => {
    const { html, text } = renderEmail(
      {
        preheader: 'x',
        heading: 'Welcome',
        paragraphs: [],
        eyebrow: 'Driver invite',
        card: {
          label: 'Driver account',
          title: 'Liberty <Schools>',
          status: { text: 'Ready to set up', tone: 'blue' },
          rows: [{ label: 'Link expires', value: 'In 7 days' }],
        },
      },
      'https://app.example',
    );
    expect(html).toContain('Driver invite');
    expect(html).toContain('Liberty &lt;Schools&gt;');
    expect(html).toContain('Ready to set up');
    expect(html).toContain('In 7 days');
    expect(html).not.toContain('/email/banners/');
    expect(text).toContain(
      'Driver account: Liberty <Schools> (Ready to set up)',
    );
  });

  it('keeps the basic design available (EMAIL_DESIGN=basic)', () => {
    const { html, text } = renderBasicEmail(
      {
        preheader: 'x',
        heading: 'Plain <b>',
        paragraphs: ['Hello'],
        button: { label: 'Go', url: 'https://a.b' },
      },
      'https://a.b',
    );
    expect(html).toContain('https://a.b/email/ajo-logo.png');
    expect(html).not.toContain('/email/banners/');
    expect(html).toContain('Plain &lt;b&gt;');
    expect(text).toContain('Go: https://a.b');
  });

  it('adds the product shot with alt text', () => {
    const { html } = renderEmail(
      {
        preheader: 'x',
        heading: 'Hi',
        paragraphs: [],
        image: { src: 'parent', alt: 'Parent app <map>' },
      },
      'https://app.example',
    );
    expect(html).toContain('https://app.example/email/shots/parent.jpg');
    expect(html).toContain('alt="Parent app &lt;map&gt;"');
  });
});
