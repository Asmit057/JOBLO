import { Component, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { AuthService } from '../core/auth';
import { Notify, UI } from '../core/ui';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [UI],
  template: `
  <div class="wrap">
    <section class="hero">
      <div class="brand"><span class="logo"><mat-icon>bolt</mat-icon></span> LOJOB</div>
      <h2>Your job search, on autopilot.</h2>
      <p>LOJOB finds jobs that fit your verified profile across India and remote, scores every one transparently,
        and applies for you wherever that's allowed.</p>
      <ul>
        <li><mat-icon>travel_explore</mat-icon> 14 job sources, searched in the background</li>
        <li><mat-icon>insights</mat-icon> A clear match score for every job</li>
        <li><mat-icon>send</mat-icon> Automatic applications, with your original or a tailored resume</li>
        <li><mat-icon>verified_user</mat-icon> Only verified facts, never invented, CAPTCHAs never bypassed</li>
      </ul>
    </section>
    <section class="panel"><mat-card class="card">
      <h1>Welcome</h1>
      <p class="muted">Sign in or create your account to get started.</p>
      <mat-tab-group>
        <mat-tab label="Sign in">
          <form (ngSubmit)="login()" class="form">
            <mat-form-field appearance="outline"><mat-label>Email</mat-label>
              <input matInput name="email" type="email" [(ngModel)]="email" required autocomplete="username"></mat-form-field>
            <mat-form-field appearance="outline"><mat-label>Password</mat-label>
              <input matInput name="password" type="password" [(ngModel)]="password" required autocomplete="current-password"></mat-form-field>
            <button mat-flat-button color="primary" [disabled]="busy()">Sign in</button>
          </form>
        </mat-tab>
        <mat-tab label="Create account">
          <form (ngSubmit)="register()" class="form">
            <mat-form-field appearance="outline"><mat-label>Full name</mat-label>
              <input matInput name="name" [(ngModel)]="fullName" required></mat-form-field>
            <mat-form-field appearance="outline"><mat-label>Email</mat-label>
              <input matInput name="remail" type="email" [(ngModel)]="email" required></mat-form-field>
            <mat-form-field appearance="outline"><mat-label>Password</mat-label>
              <input matInput name="rpassword" type="password" [(ngModel)]="password" required autocomplete="new-password">
              <mat-hint>At least 8 characters, with a letter and a digit</mat-hint></mat-form-field>
            <button mat-flat-button color="primary" [disabled]="busy()">Create account</button>
          </form>
        </mat-tab>
      </mat-tab-group>
    </mat-card></section>
  </div>`,
  styles: [`
    .wrap { display: grid; grid-template-columns: 1.1fr 1fr; min-height: 100vh; }
    .hero { color: #fff; padding: 56px 64px; display: flex; flex-direction: column; justify-content: center;
      background: radial-gradient(circle at 20% 20%, rgba(255,255,255,.12), transparent 40%),
        linear-gradient(140deg, #1d4ed8 0%, #4f46e5 55%, #7c3aed 100%); }
    .brand { display: flex; align-items: center; gap: 12px; font-weight: 800; font-size: 20px; letter-spacing: .08em; }
    .logo { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; background: rgba(255,255,255,.18); }
    .hero h2 { font-size: 36px; line-height: 1.15; font-weight: 700; margin: 40px 0 12px; max-width: 520px; }
    .hero p { font-size: 15.5px; line-height: 1.6; opacity: .9; max-width: 520px; margin: 0; }
    .hero ul { list-style: none; padding: 0; margin: 32px 0 0; display: grid; gap: 14px; }
    .hero li { display: flex; align-items: center; gap: 12px; font-size: 14.5px; opacity: .95; }
    .hero li mat-icon { background: rgba(255,255,255,.16); border-radius: 9px; padding: 6px; width: 32px; height: 32px; font-size: 20px; }
    .panel { display: grid; place-items: center; padding: 32px 20px; background: var(--jb-bg); }
    .card { width: 100%; max-width: 420px; padding: 12px 8px 8px; }
    .card h1 { padding: 0 16px; } .card > p { padding: 0 16px; margin: 6px 0 8px; }
    .form { display: flex; flex-direction: column; gap: 12px; padding: 20px 16px 8px; }
    .form button { height: 44px; }
    @media (max-width: 900px) { .wrap { grid-template-columns: 1fr; } .hero { padding: 32px 24px; } .hero ul { display: none; }
      .hero h2 { font-size: 26px; margin-top: 20px; } }
  `],
})
export class LoginComponent {
  private auth = inject(AuthService);
  private router = inject(Router);
  private notify = inject(Notify);
  email = ''; password = ''; fullName = '';
  busy = signal(false);

  login(after = '/dashboard'): void {
    this.busy.set(true);
    this.auth.login(this.email, this.password).subscribe({
      next: () => this.router.navigateByUrl(after),
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
  register(): void {
    this.busy.set(true);
    this.auth.register(this.email, this.password, this.fullName).subscribe({
      next: () => this.login('/setup'),
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
}
