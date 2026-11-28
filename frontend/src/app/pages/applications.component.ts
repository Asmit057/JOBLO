import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { Notify, pretty, STATUS_COLORS, UI } from '../core/ui';

@Component({
  selector: 'app-applications',
  standalone: true,
  imports: [UI],
  template: `
  <div class="page-head"><div><h1>Applications</h1><p class="page-sub">Every application, its status and the evidence behind it.</p></div>
    <div class="actions">
      <button mat-stroked-button (click)="scanInbox()"><mat-icon>mark_email_read</mat-icon> Check inbox for replies</button>
      <button mat-flat-button color="primary" (click)="run()" [disabled]="busy()"><mat-icon>play_arrow</mat-icon> Run auto-apply now</button>
    </div>
  </div>
  @if (busy()) { <mat-progress-bar mode="indeterminate" /> }
  @if (stats(); as s) {
    <p class="muted">{{ s.submitted }} submitted ({{ s.confirmed_by_system }} confirmed by the system, {{ s.reported_by_you }} reported by you)
      @if (s.response_rate !== null) { · response rate {{ s.response_rate }}% }</p>
  }
  <div class="filters">
    <mat-form-field appearance="outline"><mat-label>Status</mat-label>
      <mat-select [(ngModel)]="f.status" (selectionChange)="load()" name="st"><mat-option [value]="null">All</mat-option>
        @for (s of statuses; track s) { <mat-option [value]="s">{{ pretty(s) }}</mat-option> }</mat-select></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Company</mat-label><input matInput [(ngModel)]="f.company" (keyup.enter)="load()" name="co"></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Role</mat-label><input matInput [(ngModel)]="f.role" (keyup.enter)="load()" name="ro"></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Location</mat-label><input matInput [(ngModel)]="f.location" (keyup.enter)="load()" name="lo"></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Source</mat-label><input matInput [(ngModel)]="f.source" (keyup.enter)="load()" name="so"></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>From</mat-label><input matInput type="date" [(ngModel)]="f.date_from" name="df"></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Confirmation</mat-label>
      <mat-select [(ngModel)]="f.confirmed" (selectionChange)="load()" name="cf"><mat-option [value]="null">Any</mat-option>
        <mat-option value="true">Confirmed by system</mat-option><mat-option value="false">Reported by you</mat-option></mat-select></mat-form-field>
    <button mat-stroked-button (click)="load()">Filter</button>
  </div>

  <mat-accordion>
  @for (a of apps(); track a.id) {
    <mat-expansion-panel (opened)="open(a)">
      <mat-expansion-panel-header>
        <mat-panel-title><span class="pill {{ colors[a.status] }}">{{ pretty(a.status) }}</span>&nbsp; <b>{{ a.job_title }}</b>&nbsp;· {{ a.company_name }}</mat-panel-title>
        <mat-panel-description>{{ a.match_score ?? '–' }}% · {{ pretty(a.mode) }} · {{ (a.submitted_at || a.updated_at) | date:'medium' }}
          @if (a.confirmation_type) { · {{ a.confirmation_type === 'MANUAL' ? 'reported by you' : 'confirmed' }} }</mat-panel-description>
      </mat-expansion-panel-header>
      @if (detail()[a.id]; as d) {
        <div class="actions wrap">
          <a mat-stroked-button [href]="d.original_url" target="_blank" rel="noopener"><mat-icon>open_in_new</mat-icon> Original listing</a>
          @if (['PENDING_APPROVAL', 'APPLICATION_FAILED'].includes(d.status)) {
            <button mat-flat-button color="primary" (click)="act(d, 'approve', { run_now: true })">Approve &amp; submit</button>
            <button mat-stroked-button color="warn" (click)="act(d, 'reject')">Reject</button> }
          @if (['ASSISTED', 'NEEDS_REVIEW', 'NEEDS_INPUT', 'APPLICATION_FAILED'].includes(d.status)) {
            <button mat-stroked-button (click)="assist(d)" matTooltip="Opens a pre-filled browser window: you solve any CAPTCHA and submit">
              <mat-icon>open_in_browser</mat-icon> Open pre-filled form</button>
            <button mat-stroked-button (click)="kit(d)">Apply-yourself kit</button>
            <button mat-stroked-button (click)="act(d, 'mark-submitted')">I submitted it</button> }
          @if (d.status === 'READY_TO_APPLY') { <button mat-stroked-button color="warn" (click)="act(d, 'reject')">Cancel</button> }
          @if (d.has_evidence) { <button mat-button (click)="api.open('/applications/' + d.id + '/evidence')">Evidence</button> }
          @if (d.generated_resume_id) { <button mat-button (click)="api.open('/resumes/generated/' + d.generated_resume_id + '/preview')">Resume used</button> }
        </div>

        @if (d.suggested_status) {
          <mat-card class="suggest"><mat-card-content>
            <b>Suggested from your inbox: {{ pretty(d.suggested_status) }}</b><p class="small">{{ d.suggestion_reason }}</p>
            <button mat-flat-button color="primary" (click)="act(d, 'suggestion/accept')">Accept</button>
            <button mat-button (click)="act(d, 'suggestion/dismiss')">Dismiss</button></mat-card-content></mat-card>
        }

        @if (d.status === 'NEEDS_INPUT') {
          <mat-card class="suggest"><mat-card-content><b>Questions to answer</b> (saved to your Answer Bank)
            @for (q of d.pending_questions; track q.key) {
              <mat-form-field appearance="outline" class="full"><mat-label>{{ q.label }}</mat-label>
                @if (q.options?.length) {
                  <mat-select [(ngModel)]="answers[q.key]" [name]="q.key">@for (o of q.options; track o) { <mat-option [value]="o">{{ o }}</mat-option> }</mat-select>
                } @else { <input matInput [(ngModel)]="answers[q.key]" [name]="q.key"> }
                <mat-hint>{{ q.reason }}</mat-hint></mat-form-field>
            }
            <button mat-flat-button color="primary" (click)="answer(d)">Save answers</button></mat-card-content></mat-card>
        }

        @if (['APPLIED', 'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'REJECTED', 'OFFER_RECEIVED'].includes(d.status)) {
          <div class="inline">
            <mat-form-field appearance="outline"><mat-label>Update status</mat-label>
              <mat-select [(ngModel)]="next[d.id]" [name]="'ns' + d.id">
                @for (s of post; track s) { <mat-option [value]="s">{{ pretty(s) }}</mat-option> }</mat-select></mat-form-field>
            @if (next[d.id] === 'INTERVIEW_SCHEDULED') {
              <mat-form-field appearance="outline"><mat-label>Interview at</mat-label><input matInput type="datetime-local" [(ngModel)]="when[d.id]" [name]="'w' + d.id"></mat-form-field> }
            <button mat-stroked-button (click)="setStatus(d)" [disabled]="!next[d.id]">Save</button>
          </div>
        }
        <mat-form-field appearance="outline" class="full"><mat-label>Notes (private)</mat-label>
          <textarea matInput rows="2" [(ngModel)]="d.notes" [name]="'n' + d.id" (blur)="saveNotes(d)"></textarea></mat-form-field>

        <div class="grid2">
          <div><h3>Details</h3>
            <p class="small">Channel: {{ pretty(d.channel) }} · Source: {{ d.source_key }} · Attempts: {{ d.attempts }}<br>
              Resume: {{ d.resume_note || '—' }}<br>
              @if (d.confirmation_text) { Confirmation: {{ d.confirmation_text }}<br> }
              @if (d.interview_at) { Interview: {{ d.interview_at | date:'medium' }}<br> }
              @if (d.error) { <span class="bad-text">Error: {{ d.error }}</span> }</p>
            @if (d.answers?.length) { <h3>What was filled in</h3>
              <table class="simple small">@for (x of d.answers; track $index) { <tr><td>{{ x.label }}</td><td>{{ x.value }}</td><td class="muted">{{ x.source }}</td></tr> }</table> }
          </div>
          <div><h3>Log</h3>
            <table class="simple small">@for (l of d.logs; track $index) {
              <tr><td class="muted">{{ l.created_at | date:'short' }}</td><td [class.bad-text]="l.level === 'ERROR'">{{ l.message }}</td></tr> }</table></div>
        </div>
      } @else { <mat-progress-bar mode="indeterminate" /> }
    </mat-expansion-panel>
  } @empty { <p>No applications yet. Run auto-apply, or open a job and click Apply.</p> }
  </mat-accordion>`,
  styles: [`.suggest { margin: 12px 0; background: #fffde7; } .wrap { flex-wrap: wrap; margin-bottom: 12px; }`],
})
export class ApplicationsComponent implements OnInit {
  api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  colors = STATUS_COLORS;
  apps = signal<any[]>([]);
  detail = signal<Record<string, any>>({});
  stats = signal<any>(null);
  busy = signal(false);
  f: any = { status: null, company: '', role: '', location: '', source: '', date_from: '', confirmed: null };
  answers: Record<string, string> = {};
  next: Record<string, string> = {};
  when: Record<string, string> = {};
  statuses = ['PENDING_APPROVAL', 'NEEDS_INPUT', 'READY_TO_APPLY', 'ASSISTED', 'NEEDS_REVIEW', 'APPLIED', 'APPLICATION_FAILED',
    'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'REJECTED', 'OFFER_RECEIVED', 'CANCELLED'];
  post = ['APPLIED', 'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'REJECTED', 'OFFER_RECEIVED'];

  ngOnInit(): void { this.load(); }
  load(): void {
    this.api.get('/applications', { ...this.f, limit: 200 }).subscribe(r => this.apps.set(r.items));
    this.api.get('/applications/stats').subscribe(s => this.stats.set(s));
  }
  open(a: any): void { this.api.get(`/applications/${a.id}`).subscribe(d => this.detail.update(m => ({ ...m, [a.id]: d }))); }
  private refresh(d: any): void { this.open(d); this.load(); }
  act(d: any, action: string, params?: any): void {
    this.api.post(`/applications/${d.id}/${action}`, {}, params).subscribe({
      next: () => { this.notify.ok('Done'); this.refresh(d); }, error: e => this.notify.err(e),
    });
  }
  answer(d: any): void {
    const answers = Object.fromEntries(d.pending_questions.map((q: any) => [q.key, this.answers[q.key] ?? '']));
    this.api.post(`/applications/${d.id}/answers`, { answers }).subscribe({
      next: () => { this.notify.ok('Saved: it will be retried on the next run'); this.refresh(d); }, error: e => this.notify.err(e),
    });
  }
  setStatus(d: any): void {
    const body: any = { status: this.next[d.id] };
    if (body.status === 'INTERVIEW_SCHEDULED' && this.when[d.id]) body.interview_at = new Date(this.when[d.id]).toISOString();
    this.api.patch(`/applications/${d.id}/status`, body).subscribe({ next: () => this.refresh(d), error: e => this.notify.err(e) });
  }
  saveNotes(d: any): void { this.api.put(`/applications/${d.id}/notes`, { notes: d.notes || null }).subscribe(); }
  kit(d: any): void {
    this.api.get(`/applications/${d.id}/kit`).subscribe(k => {
      const text = Object.entries(k.profile).map(([key, v]) => `${pretty(key)}: ${v}`).join('\n')
        + '\n\n' + k.answers.map((x: any) => `${x.question}: ${x.answer}`).join('\n');
      navigator.clipboard?.writeText(text);
      this.notify.ok('Your details were copied to the clipboard. Opening the listing.');
      window.open(k.apply_url || k.original_url, '_blank', 'noopener');
    });
  }
  assist(d: any): void {
    this.api.post(`/applications/${d.id}/assist-browser`).subscribe({
      next: () => this.notify.ok('A pre-filled browser window is opening on this computer: finish and submit it there'),
      error: e => this.notify.err(e),
    });
  }
  run(): void {
    this.busy.set(true);
    this.api.post('/applications/run').subscribe({
      next: r => { this.notify.ok(`${r.dry_run ? 'Dry run' : 'Live'}: ` + (Object.entries(r.results).map(([k, v]) => `${v} ${k}`).join(', ') || 'nothing ready')); this.busy.set(false); this.load(); },
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
  scanInbox(): void {
    this.api.post('/applications/inbox-scan').subscribe({
      next: r => { this.notify.ok(`Inbox: ${r.status}, ${r.suggestions ?? 0} suggestion(s)`); this.load(); }, error: e => this.notify.err(e),
    });
  }
}
