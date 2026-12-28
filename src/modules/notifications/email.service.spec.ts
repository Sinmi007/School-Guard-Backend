import { ConfigService } from '@nestjs/config';
import {
  EmailService,
  isReservedTestAddress,
  parseFrom,
} from './email.service';

const config = (values: Record<string, string>) =>
  ({
    get: (k: string, d?: string) => values[k] ?? d,
  }) as unknown as ConfigService;

describe('parseFrom', () => {
  it('splits a display name from the address', () => {
    expect(parseFrom('Àjò Safe Journey <hello@x.com>')).toEqual({
      name: 'Àjò Safe Journey',
      email: 'hello@x.com',
    });
    expect(parseFrom('"Àjò" <hello@x.com>')).toEqual({
      name: 'Àjò',
      email: 'hello@x.com',
    });
    expect(parseFrom('hello@x.com')).toEqual({ email: 'hello@x.com' });
  });
});

describe('EmailService', () => {
  const realFetch = global.fetch;
  afterEach(() => {
    global.fetch = realFetch;
  });

  it('with no provider it only logs, and never calls out', async () => {
    const fetchMock = jest.fn();
    global.fetch = fetchMock;
    const svc = new EmailService(config({}));
    await svc.sendMail({ to: 'a@b.com', subject: 's', html: '<p>h</p>' });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('sends through the Brevo API with the parsed sender', async () => {
    const fetchMock = jest
      .fn()
      .mockResolvedValue({ ok: true, text: () => Promise.resolve('') });
    global.fetch = fetchMock;
    const svc = new EmailService(
      config({
        BREVO_API_KEY: 'key-123',
        SMTP_FROM: 'Àjò Safe Journey <hello@x.com>',
      }),
    );
    await svc.deliver({
      to: 'parent@y.com',
      subject: 'Hi',
      html: '<p>Hello</p>',
    });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('https://api.brevo.com/v3/smtp/email');
    expect((init.headers as Record<string, string>)['api-key']).toBe('key-123');
    expect(JSON.parse(init.body as string)).toEqual({
      sender: { name: 'Àjò Safe Journey', email: 'hello@x.com' },
      to: [{ email: 'parent@y.com' }],
      subject: 'Hi',
      htmlContent: '<p>Hello</p>',
    });
  });

  it('reports a Brevo rejection as an error (logged, not thrown, by sendMail)', async () => {
    global.fetch = jest.fn().mockResolvedValue({
      ok: false,
      status: 401,
      text: () => Promise.resolve('unauthorized'),
    });
    const svc = new EmailService(config({ BREVO_API_KEY: 'bad' }));
    await expect(
      svc.deliver({ to: 'a@b.com', subject: 's', html: 'h' }),
    ).rejects.toThrow('Brevo responded 401');
    await expect(
      svc.sendMail({ to: 'a@b.com', subject: 's', html: 'h' }),
    ).resolves.toBeUndefined();
  });

  it('returns at once even if the provider hangs (the caller never waits)', async () => {
    global.fetch = jest.fn(() => new Promise(() => undefined)); // never settles
    const svc = new EmailService(config({ BREVO_API_KEY: 'k' }));
    const started = Date.now();
    await svc.sendMail({ to: 'a@b.com', subject: 's', html: 'h' });
    expect(Date.now() - started).toBeLessThan(100);
  });

  it('never sends to reserved test domains like example.com', async () => {
    const fetchMock = jest.fn();
    global.fetch = fetchMock;
    const svc = new EmailService(config({ BREVO_API_KEY: 'k' }));
    await svc.sendMail({
      to: 'tunde-123@example.com',
      subject: 's',
      html: 'h',
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(isReservedTestAddress('a@mail.example.org')).toBe(true);
    expect(isReservedTestAddress('a@school.test')).toBe(true);
    expect(isReservedTestAddress('parent@gmail.com')).toBe(false);
    expect(isReservedTestAddress('x@myexample.com')).toBe(false);
  });
});
