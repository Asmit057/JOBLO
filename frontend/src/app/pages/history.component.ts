import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { pretty, STATUS_COLORS, UI } from '../core/ui';

@Component({
  selector: 'app-history',
  standalone: true,
  imports: [UI],
  template: `
  <h1>History</h1>
  <mat-tab-group>
    <mat-tab label="Applications">
      <table mat-table [dataSource]="apps()" class="full">
        <ng-container matColumnDef="date"><th mat-header-cell *matHeaderCellDef>Date</th><td mat-cell *matCellDef="let a">{{ (a.submitted_at || a.created_at) | date:'mediumDate' }}</td></ng-container>
        <ng-container matColumnDef="job"><th mat-header-cell *matHeaderCellDef>Job</th><td mat-cell *matCellDef="let a"><b>{{ a.job_title }}</b><div class="small">{{ a.company_name }} · {{ a.source_key }}</div></td></ng-container>
        <ng-container matColumnDef="status"><th mat-header-cell *matHeaderCellDef>Status</th><td mat-cell *matCellDef="let a"><span class="pill {{ colors[a.status] }}">{{ pretty(a.status) }}</span></td></ng-container>
        <ng-container matColumnDef="how"><th mat-header-cell *matHeaderCellDef>How</th><td mat-cell *matCellDef="let a" class="small">{{ pretty(a.mode) }} · {{ pretty(a.channel) }}
          @if (a.confirmation_type) { <div>{{ a.confirmation_type === 'MANUAL' ? 'reported by you' : 'confirmed (' + pretty(a.confirmation_type) + ')' }}</div> }</td></ng-container>
        <ng-container matColumnDef="link"><th mat-header-cell *matHeaderCellDef></th><td mat-cell *matCellDef="let a">
          <a mat-icon-button [href]="a.original_url" target="_blank" rel="noopener"><mat-icon>open_in_new</mat-icon></a></td></ng-container>
        <tr mat-header-row *matHeaderRowDef="acols"></tr><tr mat-row *matRowDef="let row; columns: acols"></tr>
      </table>
    </mat-tab>
    <mat-tab label="Discovery runs">
      <table mat-table [dataSource]="runs()" class="full">
        <ng-container matColumnDef="when"><th mat-header-cell *matHeaderCellDef>Started</th><td mat-cell *matCellDef="let r">{{ r.started_at | date:'medium' }} <span class="small muted">({{ r.trigger }})</span></td></ng-container>
        <ng-container matColumnDef="status"><th mat-header-cell *matHeaderCellDef>Status</th><td mat-cell *matCellDef="let r">{{ pretty(r.status) }}</td></ng-container>
        <ng-container matColumnDef="counts"><th mat-header-cell *matHeaderCellDef>Jobs</th><td mat-cell *matCellDef="let r">{{ r.jobs_fetched }} fetched · {{ r.jobs_linked }} new · {{ r.matches_scored }} scored</td></ng-container>
        <tr mat-header-row *matHeaderRowDef="rcols"></tr><tr mat-row *matRowDef="let row; columns: rcols"></tr>
      </table>
    </mat-tab>
    <mat-tab label="Settings changes">
      <table mat-table [dataSource]="changes()" class="full">
        <ng-container matColumnDef="when"><th mat-header-cell *matHeaderCellDef>When</th><td mat-cell *matCellDef="let c">{{ c.created_at | date:'medium' }}</td></ng-container>
        <ng-container matColumnDef="what"><th mat-header-cell *matHeaderCellDef>Change</th><td mat-cell *matCellDef="let c">{{ pretty(c.action) }}</td></ng-container>
        <ng-container matColumnDef="details"><th mat-header-cell *matHeaderCellDef>Details</th><td mat-cell *matCellDef="let c" class="small">{{ describe(c.details) }}</td></ng-container>
        <tr mat-header-row *matHeaderRowDef="ccols"></tr><tr mat-row *matRowDef="let row; columns: ccols"></tr>
      </table>
    </mat-tab>
  </mat-tab-group>`,
})
export class HistoryComponent implements OnInit {
  private api = inject(ApiService);
  pretty = pretty;
  colors = STATUS_COLORS;
  apps = signal<any[]>([]);
  runs = signal<any[]>([]);
  changes = signal<any[]>([]);
  acols = ['date', 'job', 'status', 'how', 'link'];
  rcols = ['when', 'status', 'counts'];
  ccols = ['when', 'what', 'details'];

  ngOnInit(): void {
    this.api.get('/applications', { limit: 200 }).subscribe(r => this.apps.set(r.items));
    this.api.get('/jobs/runs', { limit: 50 }).subscribe(r => this.runs.set(r));
    this.api.get('/settings/history', { limit: 100 }).subscribe(r => this.changes.set(r));
  }
  describe(d: any): string {
    const changes = d?.changes ?? d;
    return Object.entries(changes ?? {}).map(([k, v]) => `${pretty(k)}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ');
  }
}
