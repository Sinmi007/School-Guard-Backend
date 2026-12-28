import { Injectable, Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import {
  AccountStatus,
  MembershipStatus,
  NotificationType,
  Prisma,
  UserRole,
} from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { esc, renderEmail, type EmailContent } from './email-template';
import { renderBasicEmail } from './email-template.basic';
import { EmailService } from './email.service';
import { PushService } from './push.service';

interface SchoolRef {
  id: string;
  name: string;
}

export interface DeliverInput {
  userIds: string[];
  schoolId: string | null;
  type: NotificationType;
  title: string;
  body: string;
  /** In-app path opened when the notification is tapped. */
  link?: string | null;
  /** Stored at most once per user with this key (re-sends are skipped, incl. push). */
  dedupeKey?: string;
  /** Also send to phones/browsers that turned on push (default true). */
  push?: boolean;
  /** Replaces an earlier lock-screen notification with the same tag. */
  tag?: string;
}

interface UserRef {
  id: string;
  firstName: string;
  lastName: string;
  email: string;
}

@Injectable()
export class NotificationsService {
  constructor(
    private readonly prisma: PrismaService,
    private readonly email: EmailService,
    private readonly config: ConfigService,
    private readonly push: PushService,
  ) {}

  private readonly logger = new Logger(NotificationsService.name);

  /**
   * The one way notifications go out: stored in-app for each user (skipping
   * users who already have `dedupeKey`), then pushed to their devices.
   * Returns the users that were actually notified. Push runs in the
   * background so a slow push service never delays the caller.
   */
  async deliver(input: DeliverInput): Promise<string[]> {
    const userIds = [...new Set(input.userIds)];
    const created: string[] = [];
    await Promise.all(
      userIds.map(async (userId) => {
        try {
          await this.prisma.notification.create({
            data: {
              userId,
              schoolId: input.schoolId,
              type: input.type,
              title: input.title,
              body: input.body,
              link: input.link ?? null,
              dedupeKey: input.dedupeKey ?? null,
            },
          });
          created.push(userId);
        } catch (e) {
          // Already sent with this dedupeKey.
          if (
            e instanceof Prisma.PrismaClientKnownRequestError &&
            e.code === 'P2002'
          )
            return;
          throw e;
        }
      }),
    );
    if (created.length && input.push !== false) {
      void this.push
        .sendToUsers(created, {
          title: input.title,
          body: input.body,
          link: input.link,
          tag: input.tag,
        })
        .catch((e: Error) => this.logger.warn(`Push failed: ${e.message}`));
    }
    return created;
  }

  /** Active Main Admins and Managers of a school. */
  async schoolAdminIds(schoolId: string): Promise<string[]> {
    const rows = await this.prisma.schoolMembership.findMany({
      where: {
        schoolId,
        status: MembershipStatus.ACTIVE,
        role: { in: [UserRole.MAIN_ADMIN, UserRole.MANAGER] },
      },
      select: { userId: true },
    });
    return rows.map((r) => r.userId);
  }

  private get appBaseUrl(): string {
    return this.config.get<string>('APP_BASE_URL', 'http://localhost:3000');
  }

  /** Sends one email in the Àjò layout (HTML + plain text). */
  private mail(to: string, subject: string, content: EmailContent) {
    // EMAIL_DESIGN=basic switches back to the plain v1 layout.
    const render =
      this.config.get<string>('EMAIL_DESIGN') === 'basic'
        ? renderBasicEmail
        : renderEmail;
    const { html, text } = render(content, this.appBaseUrl);
    return this.email.sendMail({ to, subject, html, text });
  }

  private async createInApp(
    userId: string,
    schoolId: string | null,
    type: NotificationType,
    title: string,
    body: string,
    link: string | null = null,
  ): Promise<void> {
    await this.deliver({
      userIds: [userId],
      schoolId,
      type,
      title,
      body,
      link,
    });
  }

  async notifySuperAdminsOfRegistration(
    school: SchoolRef,
    mainAdmin: UserRef,
  ): Promise<void> {
    const superAdmins = await this.prisma.user.findMany({
      where: { isSuperAdmin: true, status: AccountStatus.ACTIVE },
      select: { id: true, email: true },
    });

    await Promise.all(
      superAdmins.map(async (admin) => {
        await this.createInApp(
          admin.id,
          school.id,
          NotificationType.SCHOOL_REGISTERED,
          'New school registration awaiting approval',
          `${school.name} was registered by ${mainAdmin.firstName} ${mainAdmin.lastName} and is pending approval.`,
          '/tower/schools',
        );
        await this.mail(
          admin.email,
          `New school registration: ${school.name}`,
          {
            preheader: `${school.name} is waiting for your review.`,
            eyebrow: 'Needs review',
            card: {
              label: 'New school',
              title: school.name,
              subtitle: `Registered by ${mainAdmin.firstName} ${mainAdmin.lastName}`,
              status: { text: 'Awaiting review', tone: 'yellow' },
            },
            image: { src: 'tower', alt: 'The Àjò school approval queue' },
            heading: 'A new school is waiting for approval',
            intro:
              'Check their details, then approve or reject them from the tower.',
            paragraphs: [
              'A school has just signed up on Àjò and finished onboarding.',
            ],
            details: [{ label: 'Contact email', value: mainAdmin.email }],
            button: {
              label: 'Review school',
              url: `${this.appBaseUrl}/tower/schools`,
            },
          },
        );
      }),
    );
  }

  /** A rejected school corrected its details and asked for another review. */
  async notifySuperAdminsOfResubmission(school: SchoolRef): Promise<void> {
    const superAdmins = await this.prisma.user.findMany({
      where: { isSuperAdmin: true, status: AccountStatus.ACTIVE },
      select: { id: true, email: true },
    });

    await Promise.all(
      superAdmins.map(async (admin) => {
        await this.createInApp(
          admin.id,
          school.id,
          NotificationType.SCHOOL_REGISTERED,
          'School resubmitted for approval',
          `${school.name} updated its details after a rejection and is pending approval again.`,
          '/tower/schools',
        );
        await this.mail(admin.email, `School resubmitted: ${school.name}`, {
          preheader: `${school.name} updated its details and wants another review.`,
          eyebrow: 'Resubmitted',
          card: {
            label: 'Resubmitted',
            title: school.name,
            subtitle: 'Details updated after a rejection',
            status: { text: 'Awaiting review', tone: 'yellow' },
          },
          image: { src: 'tower', alt: 'The Àjò school approval queue' },
          heading: 'A school is ready for another look',
          intro: 'They updated their details after being rejected.',
          paragraphs: [
            `<strong>${esc(school.name)}</strong> made changes and asked for a new review.`,
          ],
          button: {
            label: 'Review school',
            url: `${this.appBaseUrl}/tower/schools`,
          },
        });
      }),
    );
  }

  async notifySchoolApproved(
    school: SchoolRef,
    mainAdmin: UserRef,
  ): Promise<void> {
    await this.createInApp(
      mainAdmin.id,
      school.id,
      NotificationType.SCHOOL_APPROVED,
      'Your school has been approved',
      `${school.name} has been approved. You now have access to operational features.`,
      '/school/dashboard',
    );
    await this.mail(mainAdmin.email, `${school.name} is approved on Àjò`, {
      preheader: 'Your school is approved. Here’s how to get started.',
      eyebrow: 'Approved',
      card: {
        label: 'Your school',
        title: school.name,
        subtitle: 'School transport on Àjò',
        status: { text: 'Approved', tone: 'green' },
      },
      image: {
        src: 'school',
        alt: 'Àjò Control Tower with a bus on the live map',
      },
      heading: 'You’re all set, your school is approved',
      intro: `${school.name} can now run its school transport on Àjò.`,
      paragraphs: [
        `Hi ${esc(mainAdmin.firstName)}, here’s how to get your first bus on the road:`,
      ],
      steps: [
        '<strong>Add your students</strong>: one by one, or import a spreadsheet.',
        '<strong>Invite your drivers</strong>: they set up their account on their phone.',
        '<strong>Create buses and routes</strong>: search stops on the map and put students on them.',
        '<strong>Invite parents</strong>: they follow the bus live and get alerts.',
      ],
      button: {
        label: 'Open your dashboard',
        url: `${this.appBaseUrl}/school/dashboard`,
      },
    });
  }

  async notifySchoolRejected(
    school: SchoolRef,
    mainAdmin: UserRef,
    reason: string,
  ): Promise<void> {
    await this.createInApp(
      mainAdmin.id,
      school.id,
      NotificationType.SCHOOL_REJECTED,
      'Your school registration needs attention',
      `Your registration for ${school.name} was rejected. Reason: ${reason}`,
      '/school/dashboard',
    );
    await this.mail(
      mainAdmin.email,
      'Your Àjò registration needs a few changes',
      {
        preheader: `We couldn’t approve ${school.name} yet. Here’s why.`,
        eyebrow: 'Action needed',
        card: {
          label: 'Your school',
          title: school.name,
          subtitle: 'Registration',
          status: { text: 'Changes needed', tone: 'red' },
        },
        heading: 'Your registration needs a few changes',
        intro: 'Nothing is lost: fix the details below and resubmit.',
        paragraphs: [
          `Hi ${esc(mainAdmin.firstName)}, we couldn’t approve <strong>${esc(school.name)}</strong> yet.`,
        ],
        callout: `<strong>Reason:</strong> ${esc(reason)}`,
        button: {
          label: 'Update your details',
          url: `${this.appBaseUrl}/school/dashboard`,
        },
        note: 'Once you’ve made the changes, resubmit and we’ll review your school again.',
      },
    );
  }

  async notifyManagerInvited(
    invitation: { firstName: string; email: string },
    school: SchoolRef,
    rawToken: string,
  ): Promise<void> {
    // Matches the frontend route /admin-invitations/[token].
    const acceptUrl = `${this.appBaseUrl}/admin-invitations/${encodeURIComponent(rawToken)}`;
    await this.mail(
      invitation.email,
      `You’re invited to help run ${school.name} on Àjò`,
      {
        preheader: `${school.name} invited you to manage its school transport on Àjò.`,
        eyebrow: 'Manager invite',
        card: {
          label: 'Invitation',
          title: school.name,
          subtitle: `For ${invitation.firstName} · Manager`,
          status: { text: 'Waiting for you', tone: 'blue' },
        },
        image: {
          src: 'school',
          alt: 'Àjò Control Tower with a bus on the live map',
        },
        heading: `Join ${school.name} on Àjò`,
        intro: 'You’ve been invited to help run the school’s transport.',
        paragraphs: [
          `Hi ${esc(invitation.firstName)}, as a manager you can look after students, drivers, buses, routes and parents, and follow every trip live.`,
        ],
        button: { label: 'Accept invitation', url: acceptUrl },
        note: 'This link works once and expires soon. If you weren’t expecting it, you can ignore this email.',
      },
    );
  }

  async notifyDriverInvited(
    driver: { firstName: string; email: string },
    school: SchoolRef,
    rawToken: string,
  ): Promise<void> {
    // Matches the frontend route /driver-invitations/[token].
    const acceptUrl = `${this.appBaseUrl}/driver-invitations/${encodeURIComponent(rawToken)}`;
    await this.mail(
      driver.email,
      `${school.name} added you as a driver on Àjò`,
      {
        preheader:
          'Set up your driver account to see your bus, route and stops.',
        eyebrow: 'Driver invite',
        card: {
          label: 'Driver account',
          title: school.name,
          subtitle: `Driver · ${driver.firstName}`,
          status: { text: 'Ready to set up', tone: 'blue' },
          rows: [
            { label: 'Works on', value: 'Your phone' },
            { label: 'Link expires', value: 'In 7 days' },
          ],
        },
        image: {
          src: 'driver',
          alt: 'The Àjò driver app showing the next stop',
        },
        heading: `Welcome aboard, ${driver.firstName}`,
        intro: `${school.name} has added you as a driver.`,
        paragraphs: [
          'Set up your account on the phone you’ll drive with. It takes a minute:',
        ],
        steps: [
          'Tap the button below and choose a password.',
          'See your bus, your route and the children at each stop.',
          'Start a trip: parents follow the bus live, and the app guides you stop by stop.',
        ],
        button: { label: 'Set up my account', url: acceptUrl },
        note: 'The link works once. If it expires, ask your school for a new one.',
      },
    );
  }

  async notifyDriverAccepted(
    inviterId: string,
    school: SchoolRef,
    driverName: string,
  ): Promise<void> {
    await this.createInApp(
      inviterId,
      school.id,
      NotificationType.DRIVER_ACCEPTED,
      'Driver account set up',
      `${driverName} accepted their invitation and can now use the Driver Portal.`,
      '/school/drivers',
    );
  }

  // ---------------------------------------------------------------------------
  // Parents (M6)
  // ---------------------------------------------------------------------------

  /** Public registration link for a school (frontend route /register/parent). */
  parentRegistrationUrl(publicToken: string): string {
    return `${this.appBaseUrl}/register/parent?school=${encodeURIComponent(publicToken)}`;
  }

  async sendParentInvite(
    email: string,
    school: SchoolRef,
    url: string,
  ): Promise<void> {
    await this.mail(
      email,
      `Follow your child’s school bus with ${school.name}`,
      {
        preheader: `${school.name} uses Àjò: see the school bus live and get alerts.`,
        eyebrow: 'Parent invite',
        card: {
          label: 'Live bus tracking',
          title: school.name,
          subtitle: 'School transport on Àjò',
          status: { text: 'Available', tone: 'green' },
          rows: [
            { label: 'Bus location', value: 'Live map' },
            { label: 'Alerts', value: '5 min before pickup' },
          ],
        },
        image: {
          src: 'parent',
          alt: 'The Àjò parent app showing the bus 5 minutes away',
        },
        heading: 'Know exactly where the school bus is',
        intro: `${school.name} uses Àjò to keep parents updated.`,
        paragraphs: [
          'See the bus on a live map, get an alert when it’s about 5 minutes from your stop, and know when your child boards and is dropped off.',
        ],
        steps: [
          '<strong>Create your parent account</strong> with the button below.',
          '<strong>Add your child</strong> using their student ID and date of birth.',
          '<strong>The school confirms you</strong>, and you’ll see their bus straight away.',
        ],
        button: { label: 'Create my parent account', url },
      },
    );
  }

  /** In-app alert to the school's admins that a link request is waiting. */
  async notifySchoolOfParentRequest(
    school: SchoolRef,
    parentName: string,
    studentCode: string,
  ): Promise<void> {
    const admins = await this.prisma.schoolMembership.findMany({
      where: {
        schoolId: school.id,
        status: MembershipStatus.ACTIVE,
        role: { in: [UserRole.MAIN_ADMIN, UserRole.MANAGER] },
      },
      select: { userId: true },
    });
    for (const a of admins) {
      await this.createInApp(
        a.userId,
        school.id,
        NotificationType.PARENT_LINK_REQUESTED,
        'Parent link request',
        `${parentName} asked to be linked to student ${studentCode}.`,
        '/school/parents',
      );
    }
  }

  async notifyParentAccountDecision(
    parent: { id: string; email: string; firstName: string },
    school: SchoolRef,
    approved: boolean,
    reason?: string | null,
  ): Promise<void> {
    const title = approved
      ? 'Your parent account is approved'
      : 'Your parent account was not approved';
    const body = approved
      ? `${school.name} approved your Àjò parent account.`
      : `${school.name} did not approve your parent account.${reason ? ` Reason: ${reason}` : ''}`;
    await this.createInApp(
      parent.id,
      school.id,
      approved
        ? NotificationType.PARENT_APPROVED
        : NotificationType.PARENT_REJECTED,
      title,
      body,
      '/parent',
    );
    await this.mail(parent.email, title, {
      preheader: approved
        ? 'Your Àjò parent account is ready.'
        : 'An update on your Àjò parent account.',
      eyebrow: approved ? 'Account approved' : 'Account update',
      card: {
        label: 'Parent account',
        title: school.name,
        subtitle: `For ${parent.firstName}`,
        status: approved
          ? { text: 'Approved', tone: 'green' }
          : { text: 'Not approved', tone: 'red' },
      },
      ...(approved && {
        image: {
          src: 'parent',
          alt: 'The Àjò parent app showing the bus 5 minutes away',
        },
      }),
      heading: approved
        ? 'Your parent account is approved'
        : 'About your parent account',
      intro: approved
        ? `${school.name} has approved your account.`
        : `${school.name} couldn’t approve your account.`,
      paragraphs: [
        approved
          ? `Hi ${esc(parent.firstName)}, you’re in. Add your child in the app if you haven’t yet, and turn on alerts to hear when the bus is close.`
          : `Hi ${esc(parent.firstName)}, the school couldn’t approve your parent account.`,
      ],
      ...(!approved &&
        reason && { callout: `<strong>Reason:</strong> ${esc(reason)}` }),
      button: { label: 'Open Àjò', url: `${this.appBaseUrl}/app` },
      ...(!approved && {
        note: 'If you think this is a mistake, please contact the school.',
      }),
    });
  }

  async notifyParentLinkDecision(
    parent: { id: string; email: string; firstName: string },
    school: SchoolRef,
    studentFirstName: string,
    approved: boolean,
    reason?: string | null,
  ): Promise<void> {
    const title = approved
      ? `You're now linked to ${studentFirstName}`
      : `Your request to link to a student was not approved`;
    const body = approved
      ? `${school.name} confirmed you as ${studentFirstName}'s parent/guardian. You can now see their bus and pickup details.`
      : `${school.name} could not confirm your link request.${reason ? ` Reason: ${reason}` : ''}`;
    await this.createInApp(
      parent.id,
      school.id,
      approved
        ? NotificationType.PARENT_LINK_APPROVED
        : NotificationType.PARENT_LINK_REJECTED,
      title,
      body,
      '/parent',
    );
    await this.mail(parent.email, title, {
      preheader: approved
        ? `You can now follow ${studentFirstName}’s school bus.`
        : 'An update on your request to link to a student.',
      eyebrow: approved ? 'Child linked' : 'Link request',
      card: {
        label: approved ? 'Linked child' : 'Link request',
        title: approved ? studentFirstName : school.name,
        subtitle: approved ? school.name : 'Student link request',
        status: approved
          ? { text: 'Linked', tone: 'green' }
          : { text: 'Not confirmed', tone: 'red' },
      },
      ...(approved && {
        image: {
          src: 'parent',
          alt: 'The Àjò parent app showing the bus 5 minutes away',
        },
      }),
      heading: approved
        ? `You’re now linked to ${studentFirstName}`
        : 'About your link request',
      intro: approved
        ? `${school.name} confirmed you as ${studentFirstName}’s parent or guardian.`
        : `${school.name} couldn’t confirm your request.`,
      paragraphs: approved
        ? [
            `Hi ${esc(parent.firstName)}, you can now see ${esc(studentFirstName)}’s bus, pickup stop and today’s trips.`,
            'Turn on alerts in the app to hear when the bus is about 5 minutes away.',
          ]
        : [
            `Hi ${esc(parent.firstName)}, the school couldn’t confirm your request to link to a student.`,
          ],
      ...(!approved &&
        reason && { callout: `<strong>Reason:</strong> ${esc(reason)}` }),
      button: {
        label: approved ? `See ${studentFirstName}’s bus` : 'Open Àjò',
        url: `${this.appBaseUrl}/app`,
      },
      ...(!approved && {
        note: 'Check the student ID and date of birth, or contact the school.',
      }),
    });
  }

  /** A driver was put on a bus (only drivers who have set up their account get it). */
  async notifyBusAssigned(
    driverUserId: string,
    schoolId: string,
    bus: { code: string; plateNumber: string },
  ): Promise<void> {
    await this.deliver({
      userIds: [driverUserId],
      schoolId,
      type: NotificationType.BUS_ASSIGNED,
      title: `You're now driving ${bus.code}`,
      body: `Your school assigned you to bus ${bus.code} (${bus.plateNumber}). Your routes and stops are in the Driver app.`,
      link: '/driver',
    });
  }

  async notifyMainAdminTransferred(
    school: SchoolRef,
    newMainAdmin: { id: string },
  ): Promise<void> {
    await this.createInApp(
      newMainAdmin.id,
      school.id,
      NotificationType.MAIN_ADMIN_TRANSFERRED,
      'You are now the Main Admin',
      `You have been made the Main Admin of ${school.name}.`,
      '/school/administrators',
    );
  }
}
