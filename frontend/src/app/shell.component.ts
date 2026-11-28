import { Component, inject, OnDestroy, OnInit, signal } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { MatBadgeModule } from '@angular/material/badge';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { ApiService } from './core/api.service';
import { AuthService } from './core/auth';

@Component({
  selector: 'app-shell',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, MatSidenavModule, MatToolbarModule, MatListModule, MatIconModule,
    MatButtonModule, MatBadgeModule],
  template: `
  <mat-sidenav-container class="shell">
    <mat-sidenav mode="side" opened class="nav">
      <div class="brand">JOBLO</div>
      <mat-nav-list>
        @for (item of nav; track item.path) {
          <a mat-list-item [routerLink]="item.path" routerLinkActive="active">
            <mat-icon matListItemIcon>{{ item.icon }}</mat-icon>
            <span matListItemTitle>{{ item.label }}</span>
          </a>
        }
      </mat-nav-list>
    </mat-sidenav>
    <mat-sidenav-content>
      <mat-toolbar class="top">
        <span class="spacer"></span>
        <a mat-icon-button routerLink="/notifications" aria-label="Notifications">
          <mat-icon [matBadge]="unread() || null" matBadgeColor="warn">notifications</mat-icon>
        </a>
        <button mat-button (click)="auth.logout()"><mat-icon>logout</mat-icon> Sign out</button>
      </mat-toolbar>
      <main class="content"><router-outlet /></main>
    </mat-sidenav-content>
  </mat-sidenav-container>`,
  styles: [`
    .shell { height: 100vh; }
    .nav { width: 232px; border-right: 1px solid #e4e7eb; }
    .brand { font-size: 22px; font-weight: 700; letter-spacing: .06em; padding: 20px 24px 8px; color: #3f51b5; }
    .active { background: #e8eaf6; }
    .top { background: #fff; border-bottom: 1px solid #e4e7eb; }
    .spacer { flex: 1; }
    .content { padding: 24px; max-width: 1280px; }
  `],
})
export class ShellComponent implements OnInit, OnDestroy {
  auth = inject(AuthService);
  private api = inject(ApiService);
  unread = signal(0);
  private timer?: ReturnType<typeof setInterval>;
  nav = [
    { path: '/dashboard', icon: 'dashboard', label: 'Dashboard' },
    { path: '/jobs', icon: 'work', label: 'Jobs' },
    { path: '/applications', icon: 'send', label: 'Applications' },
    { path: '/profile', icon: 'person', label: 'Profile' },
    { path: '/resumes', icon: 'description', label: 'Resumes' },
    { path: '/answers', icon: 'quiz', label: 'Answer Bank' },
    { path: '/preferences', icon: 'tune', label: 'Job Preferences' },
    { path: '/settings', icon: 'settings', label: 'Auto-Apply Settings' },
    { path: '/integrations', icon: 'hub', label: 'Integrations' },
    { path: '/notifications', icon: 'notifications', label: 'Notifications' },
    { path: '/history', icon: 'history', label: 'History' },
  ];

  ngOnInit(): void {
    this.refresh();
    this.timer = setInterval(() => this.refresh(), 60000);
  }
  ngOnDestroy(): void { clearInterval(this.timer); }
  refresh(): void { this.api.get('/notifications/unread-count').subscribe(r => this.unread.set(r.unread)); }
}
