import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { Notify, pretty, UI } from '../core/ui';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [UI],
  template: `
  <div class="page-head">
    <div><h1>Dashboard</h1><p class="page-sub">Your job search at a glance, and what automation is doing for you.</p></div>
    <div class="actions">
      <button mat-stroked-button (click)="discover()" [disabled]="busy()"><mat-icon>travel_explore</mat-icon> Find jobs now</button>
      <button mat-flat-button color="primary" (click)="runApply()" [disabled]="busy()"><mat-icon>play_arrow</mat-icon>
        Run auto-apply now{{ settings()?.dry_run_mode ? ' (dry run)' : '' }}</button>
    </div>
  </div>
  @if (busy()) { <mat-progress-bar mode="indeterminate" /> }

  @if (setupLeft(); as left) {
    <mat-card class="setup-banner"><mat-card-content>
      <div class="sb-icon"><mat-icon>rocket_launch</mat-icon></div>
      <div class="sb-text"><b>Finish setting up LOJOB</b>
        <span>{{ left }} step{{ left === 1 ? '' : 's' }} left before LOJOB can apply for you.</span></div>
      <a mat-flat-button color="primary" routerLink="/setup">Continue setup</a>
    </mat-card-content></mat-card>
  }

  @if (d(); as d) {
    <div class="stats">
      @for (s of statCards; track s.key) {
        <mat-card class="stat"><div class="stat-icon tone-{{ s.tone }}"><mat-icon>{{ s.icon }}</mat-icon></div>
          <div><div class="num">{{ d[s.key] ?? 0 }}</div><div class="label">{{ s.label }}</div></div></mat-card>
      }
    </div>
    @if (d.today) {
      <mat-card class="today"><mat-card-content class="inline">
        <mat-icon class="muted">today</mat-icon>
        <span><b>Today:</b> {{ d.today.submitted_today }} submitted, {{ d.today.remaining }} left
          (limit {{ d.today.daily_limit ?? ('off, ceiling ' + d.today.hard_cap) }})</span>
        @if (settings()?.dry_run_mode) { <span class="pill warn">Dry-run mode</span> }
      </mat-card-content></mat-card>
    }
  }

  <div class="grid2">
    <mat-card>
      <mat-card-header><mat-card-title>Ready for auto-apply?</mat-card-title>
        <mat-card-subtitle>Fix the red items first: nothing is applied until they're done</mat-card-subtitle></mat-card-header>
      <mat-card-content>
        @for (c of readiness()?.checks ?? []; track c.key) {
          <div class="check {{ c.level }}"><mat-icon>{{ icon(c.level) }}</mat-icon><span>{{ c.message }}</span></div>
        }
      </mat-card-content>
    </mat-card>
    <mat-card>
      <mat-card-header><mat-card-title>Background automation</mat-card-title>
        <mat-card-subtitle>Runs by itself while the app is running</mat-card-subtitle></mat-card-header>
      <mat-card-content>
        <table class="simple">
          @for (t of schedule(); track t.task) {
            <tr><td><b>{{ pretty(t.task) }}</b></td>
              <td>{{ t.due_now ? 'due now' : t.state }}</td>
              <td class="muted">{{ t.last_status ?? 'never ran' }} {{ t.last_finished_at ? ('· ' + (t.last_finished_at | date:'short')) : '' }}</td>
              <td><button mat-button (click)="runTask(t.task)">Run now</button></td></tr>
          }
        </table>
        <p class="muted small">Mode: {{ schedule()[0]?.mode }}. Discovery and auto-apply pause when you pause automation.</p>
      </mat-card-content>
    </mat-card>
  </div>`,
  styles: [`.today .mat-mdc-card-content { padding: 14px 18px !important; }
    .setup-banner { background: linear-gradient(120deg, #eef2ff, #f5f0ff) !important; border-color: #d9ddff !important; }
    .setup-banner .mat-mdc-card-content { display: flex; align-items: center; gap: 16px; padding: 18px 20px !important; flex-wrap: wrap; }
    .sb-icon { width: 44px; height: 44px; border-radius: 12px; display: grid; place-items: center; color: #fff;
      background: linear-gradient(135deg, var(--mat-sys-primary), #7c4dff); }
    .sb-text { flex: 1; display: grid; gap: 2px; min-width: 220px; } .sb-text span { color: var(--jb-muted); }`],
})
export class DashboardComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  d = signal<any>(null);
  readiness = signal<any>(null);
  schedule = signal<any[]>([]);
  settings = signal<any>(null);
  busy = signal(false);
  setupLeft = signal(0);
  statCards = [
    { key: 'total_jobs_discovered', icon: 'travel_explore', tone: 'primary', label: 'Jobs discovered' },
    { key: 'jobs_matching_preferences', icon: 'tune', tone: 'info', label: 'Match your preferences' },
    { key: 'jobs_above_threshold', icon: 'trending_up', tone: 'good', label: 'Above your threshold' },
    { key: 'applications_submitted', icon: 'send', tone: 'good', label: 'Applications submitted' },
    { key: 'pending_applications', icon: 'hourglass_top', tone: 'warn', label: 'Pending' },
    { key: 'application_failures', icon: 'error_outline', tone: 'bad', label: 'Failures' },
    { key: 'interviews', icon: 'event_available', tone: 'info', label: 'Interviews' },
    { key: 'offers', icon: 'workspace_premium', tone: 'good', label: 'Offers' },
  ];

  ngOnInit(): void { this.load(); }
  load(): void {
    this.api.get('/dashboard').subscribe(r => this.d.set(r));
    this.api.get('/settings/readiness').subscribe(r => {
      this.readiness.set(r);
      const need = new Set(r.checks.filter((c: any) => c.level !== 'ok' && c.level !== 'info').map((c: any) => c.key));
      this.setupLeft.set(['resume', 'profile_verified', 'desired_titles', 'answer_bank'].filter(k => need.has(k)).length);
    });
    this.api.get('/automation/schedule').subscribe(r => this.schedule.set(r));
    this.api.get('/settings').subscribe(r => this.settings.set(r));
  }
  icon(level: string): string { return ({ ok: 'check_circle', blocker: 'error', warning: 'warning', info: 'info' } as any)[level]; }
  discover(): void {
    this.busy.set(true);
    this.api.post('/jobs/discover', {}, { wait: true }).subscribe({
      next: r => { this.notify.ok(`Discovery ${r.status}: ${r.jobs_linked} new jobs, ${r.matches_scored} scored`); this.busy.set(false); this.load(); },
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
  runApply(): void {
    this.busy.set(true);
    this.api.post('/applications/run').subscribe({
      next: r => {
        const res = Object.entries(r.results).map(([k, v]) => `${v} ${k}`).join(', ') || 'nothing ready';
        this.notify.ok(`${r.dry_run ? 'Dry run' : 'Live run'}: ${res}`); this.busy.set(false); this.load();
      },
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
  runTask(task: string): void {
    this.busy.set(true);
    this.api.post(`/automation/schedule/${task}/run-now`).subscribe({
      next: r => { this.notify.ok(`${pretty(task)}: ${r.status} ${r.message ?? ''}`); this.busy.set(false); this.load(); },
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
}
