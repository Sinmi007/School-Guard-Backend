import { Injectable, Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import * as nodemailer from 'nodemailer';

export interface SendMailOptions {
  to: string;
  subject: string;
  html: string;
  /** Plain-text version, sent alongside the HTML. */
  text?: string;
}

/** Give up on a slow provider after this long (the user never waits for it). */
const SEND_TIMEOUT_MS = 15_000;
const BREVO_URL = 'https://api.brevo.com/v3/smtp/email';

/**
 * Domains reserved for documentation and testing (RFC 2606 / 6761): mail to
 * them can never be delivered, so we never try.
 */
export function isReservedTestAddress(to: string): boolean {
  const domain = to.trim().toLowerCase().split('@').pop() ?? '';
  return (
    /^(.+\.)?example\.(com|net|org)$/.test(domain) ||
    /\.(test|example|invalid|localhost)$/.test(domain)
  );
}

/** "Àjò Safe Journey <hello@x.com>" → { name, email }. */
export function parseFrom(from: string): { name?: string; email: string } {
  const m = from.match(/^\s*"?([^"<]*?)"?\s*<([^>]+)>\s*$/);
  return m
    ? { name: m[1].trim() || undefined, email: m[2].trim() }
    : { email: from.trim() };
}

/**
 * Outgoing email. Providers, first one configured wins:
 *  1. Brevo (BREVO_API_KEY): HTTPS API, so it works on hosts that block mail ports (e.g. Render's free plan).
 *  2. SMTP (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS), e.g. Gmail with an app password.
 *  3. Neither: messages are only logged (local development and tests).
 * Sending is always in the background with a timeout: a slow or blocked
 * provider never delays the request that triggered the email.
 */
@Injectable()
export class EmailService {
  private readonly logger = new Logger(EmailService.name);
  private readonly from: string;
  private readonly brevoKey: string | null;
  private readonly transporter: nodemailer.Transporter | null;

  constructor(private readonly config: ConfigService) {
    this.from = this.config.get<string>(
      'SMTP_FROM',
      'Àjò <no-reply@example.com>',
    );
    this.brevoKey = this.config.get<string>('BREVO_API_KEY')?.trim() || null;

    const host = this.config.get<string>('SMTP_HOST')?.trim();
    if (this.brevoKey || !host) {
      this.transporter = null;
    } else {
      const port = Number(this.config.get<string>('SMTP_PORT', '587'));
      this.transporter = nodemailer.createTransport({
        host,
        port,
        secure: port === 465,
        connectionTimeout: SEND_TIMEOUT_MS,
        greetingTimeout: SEND_TIMEOUT_MS,
        socketTimeout: SEND_TIMEOUT_MS,
        auth: this.config.get<string>('SMTP_USER')
          ? {
              user: this.config.get<string>('SMTP_USER'),
              pass: this.config.get<string>('SMTP_PASS'),
            }
          : undefined,
      });
    }
    this.logger.log(
      `Email via ${this.brevoKey ? 'Brevo API' : this.transporter ? `SMTP (${host})` : 'log only (no provider configured)'}`,
    );
  }

  /** Queues the email and returns at once. Failures are logged, never thrown. */
  sendMail(options: SendMailOptions): Promise<void> {
    if (isReservedTestAddress(options.to)) {
      // Test accounts (e.g. e2e runs on the live site) would only bounce and hurt our sender reputation.
      this.logger.log(
        `[email skipped: test address] to=${options.to} subject="${options.subject}"`,
      );
      return Promise.resolve();
    }
    if (!this.brevoKey && !this.transporter) {
      this.logger.log(
        `[email disabled] to=${options.to} subject="${options.subject}"`,
      );
      return Promise.resolve();
    }
    void this.deliver(options).catch((error: unknown) =>
      this.logger.error(
        `Failed to send email to ${options.to}`,
        error instanceof Error ? error.stack : String(error),
      ),
    );
    return Promise.resolve();
  }

  /** Sends now and resolves when the provider has accepted the message. */
  async deliver(options: SendMailOptions): Promise<void> {
    if (this.brevoKey) return this.sendViaBrevo(options);
    if (this.transporter) {
      await this.transporter.sendMail({
        from: this.from,
        to: options.to,
        subject: options.subject,
        html: options.html,
        ...(options.text && { text: options.text }),
      });
      return;
    }
  }

  private async sendViaBrevo(options: SendMailOptions): Promise<void> {
    const res = await fetch(BREVO_URL, {
      method: 'POST',
      headers: {
        'api-key': this.brevoKey!,
        'content-type': 'application/json',
        accept: 'application/json',
      },
      body: JSON.stringify({
        sender: parseFrom(this.from),
        to: [{ email: options.to }],
        subject: options.subject,
        htmlContent: options.html,
        ...(options.text && { textContent: options.text }),
      }),
      signal: AbortSignal.timeout(SEND_TIMEOUT_MS),
    });
    if (!res.ok) {
      const detail = (await res.text().catch(() => '')).slice(0, 300);
      throw new Error(`Brevo responded ${res.status}: ${detail}`);
    }
  }
}
