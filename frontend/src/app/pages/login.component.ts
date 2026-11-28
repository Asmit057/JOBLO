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
    <mat-card class="card">
      <h1>JOBLO</h1>
      <p class="muted">Find matching jobs and apply automatically, where it's permitted.</p>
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
    </mat-card>
  </div>`,
  styles: [`.wrap { display: flex; justify-content: center; align-items: center; min-height: 100vh; background: #f5f7fa; }
    .card { width: 420px; padding: 24px; } h1 { margin: 0; color: #3f51b5; letter-spacing: .06em; }
    .form { display: flex; flex-direction: column; gap: 4px; padding-top: 16px; }`],
})
export class LoginComponent {
  private auth = inject(AuthService);
  private router = inject(Router);
  private notify = inject(Notify);
  email = ''; password = ''; fullName = '';
  busy = signal(false);

  login(): void {
    this.busy.set(true);
    this.auth.login(this.email, this.password).subscribe({
      next: () => this.router.navigateByUrl('/dashboard'),
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
  register(): void {
    this.busy.set(true);
    this.auth.register(this.email, this.password, this.fullName).subscribe({
      next: () => this.login(),
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
}
