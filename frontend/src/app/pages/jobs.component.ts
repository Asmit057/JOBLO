import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';
import { Notify, pretty, UI } from '../core/ui';

@Component({
  selector: 'app-jobs',
  standalone: true,
  imports: [UI, RouterLink],
  template: `
  <div class="page-head"><div><h1>Jobs</h1><p class="page-sub">Jobs found for you from every source, best matches first.</p></div>
    <div class="actions"><button mat-flat-button color="primary" (click)="discover()" [disabled]="busy()"><mat-icon>travel_explore</mat-icon> Find jobs now</button></div>
  </div>
  @if (busy()) { <mat-progress-bar mode="indeterminate" /> }
  <div class="filters">
    <mat-form-field appearance="outline"><mat-label>Search title/company</mat-label><input matInput [(ngModel)]="f.q" (keyup.enter)="load()" name="q"></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Location</mat-label><input matInput [(ngModel)]="f.location" (keyup.enter)="load()" name="loc"></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Min score</mat-label><input matInput type="number" [(ngModel)]="f.min_score" name="ms"></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>How to apply</mat-label>
      <mat-select [(ngModel)]="f.auto_apply" name="aa"><mat-option [value]="null">Any</mat-option>
        <mat-option value="true">Automatic</mat-option><mat-option value="false">You apply (assisted)</mat-option></mat-select></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Remote</mat-label>
      <mat-select [(ngModel)]="f.remote" name="rm"><mat-option [value]="null">Any</mat-option>
        <mat-option value="true">Remote only</mat-option><mat-option value="false">On-site/hybrid</mat-option></mat-select></mat-form-field>
    <mat-form-field appearance="outline"><mat-label>Sort</mat-label>
      <mat-select [(ngModel)]="f.sort" name="sort"><mat-option value="score">Best match</mat-option>
        <mat-option value="posted">Newest</mat-option><mat-option value="discovered">Recently found</mat-option></mat-select></mat-form-field>
    <button mat-stroked-button (click)="load()">Apply filters</button>
  </div>
  <p class="muted">{{ total() }} jobs</p>
  <table mat-table [dataSource]="jobs()" class="full">
    <ng-container matColumnDef="score"><th mat-header-cell *matHeaderCellDef>Match</th><td mat-cell *matCellDef="let j">
      <span class="score {{ band(j.match_score) }}">{{ j.match_score ?? '–' }}</span>
      <div class="small muted">{{ j.confidence?.toLowerCase() }}</div></td></ng-container>
    <ng-container matColumnDef="title"><th mat-header-cell *matHeaderCellDef>Role</th><td mat-cell *matCellDef="let j">
      <a [routerLink]="['/jobs', j.id]"><b>{{ j.title }}</b></a><div class="small">{{ j.company_name }} · {{ j.location || '—' }}</div>
      <div class="small muted">{{ j.matched_skills.slice(0, 5).join(', ') }}
        @if (j.missing_skills.length) { <span class="bad-text">· missing {{ j.missing_skills.slice(0, 3).join(', ') }}</span> }</div></td></ng-container>
    <ng-container matColumnDef="how"><th mat-header-cell *matHeaderCellDef>Apply</th><td mat-cell *matCellDef="let j">
      <span class="pill {{ j.auto_apply_supported ? 'good' : 'info' }}" [matTooltip]="j.auto_apply_supported ? 'Can be applied to automatically' : 'You apply via the original listing'">
        {{ j.auto_apply_supported ? (j.apply_channel === 'EMAIL' ? 'Auto · email' : 'Auto · form') : 'Assisted' }}</span></td></ng-container>
    <ng-container matColumnDef="source"><th mat-header-cell *matHeaderCellDef>Source</th><td mat-cell *matCellDef="let j" class="small">{{ j.source_key }}
      @if (j.also_on.length) { <span class="muted">+{{ j.also_on.length }}</span> }<div class="muted">{{ j.posted_at | date:'mediumDate' }}</div></td></ng-container>
    <ng-container matColumnDef="link"><th mat-header-cell *matHeaderCellDef></th><td mat-cell *matCellDef="let j">
      <a mat-icon-button [href]="j.original_url" target="_blank" rel="noopener" matTooltip="Open original listing"><mat-icon>open_in_new</mat-icon></a>
      <button mat-icon-button (click)="dismiss(j)" matTooltip="Dismiss"><mat-icon>visibility_off</mat-icon></button></td></ng-container>
    <tr mat-header-row *matHeaderRowDef="cols"></tr><tr mat-row *matRowDef="let row; columns: cols"></tr>
  </table>
  <div class="pager"><button mat-button [disabled]="offset() === 0" (click)="page(-1)">Previous</button>
    <span>{{ offset() + 1 }}–{{ offset() + jobs().length }} of {{ total() }}</span>
    <button mat-button [disabled]="offset() + jobs().length >= total()" (click)="page(1)">Next</button></div>`,
  styles: [`.score { font-weight: 700; font-size: 18px; } .score.hi { color: #2e7d32; } .score.mid { color: #ef6c00; } .score.lo { color: #9e9e9e; }`],
})
export class JobsComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  jobs = signal<any[]>([]);
  total = signal(0);
  offset = signal(0);
  busy = signal(false);
  f: any = { q: '', location: '', min_score: null, auto_apply: null, remote: null, sort: 'score' };
  cols = ['score', 'title', 'how', 'source', 'link'];

  ngOnInit(): void { this.load(); }
  load(): void {
    this.api.get('/jobs', { ...this.f, limit: 50, offset: this.offset() }).subscribe(r => { this.jobs.set(r.items); this.total.set(r.total); });
  }
  page(dir: number): void { this.offset.set(Math.max(0, this.offset() + dir * 50)); this.load(); }
  band(s: number | null): string { return s == null ? 'lo' : s >= 75 ? 'hi' : s >= 55 ? 'mid' : 'lo'; }
  discover(): void {
    this.busy.set(true);
    this.api.post('/jobs/discover', {}, { wait: true }).subscribe({
      next: r => { this.notify.ok(`${r.jobs_linked} new jobs found`); this.busy.set(false); this.load(); },
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
  dismiss(j: any): void { this.api.patch(`/jobs/${j.id}/status`, { status: 'DISMISSED' }).subscribe(() => this.load()); }
}
