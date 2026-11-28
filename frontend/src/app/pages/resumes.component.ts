import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { Notify, pretty, UI } from '../core/ui';

@Component({
  selector: 'app-resumes',
  standalone: true,
  imports: [UI],
  template: `
  <div class="page-head"><div><h1>Resumes</h1><p class="page-sub">Upload your resume, extract your details and choose which file is sent.</p></div>
    <div class="actions">
      <input #file type="file" accept=".pdf,.docx" hidden (change)="upload(file)">
      <button mat-flat-button color="primary" (click)="file.click()"><mat-icon>upload</mat-icon> Upload resume (PDF/DOCX)</button>
    </div>
  </div>
  <p class="muted">Your original is stored exactly as uploaded (encrypted) and is what "Same resume" mode sends.
    Parsing only suggests profile details for you to review.</p>
  @if (busy()) { <mat-progress-bar mode="indeterminate" /> }

  @for (r of resumes(); track r.id) {
    <mat-card>
      <mat-card-header>
        <mat-card-title>{{ r.label || r.original_filename }} @if (r.is_primary) { <span class="pill good">primary</span> }</mat-card-title>
        <mat-card-subtitle>{{ r.original_filename }} · {{ (r.file_size / 1024) | number:'1.0-0' }} KB · uploaded {{ r.created_at | date:'medium' }}
          · parse: {{ pretty(r.parse_status) }}</mat-card-subtitle>
      </mat-card-header>
      <mat-card-actions>
        <button mat-button (click)="api.download('/resumes/' + r.id + '/download', r.original_filename)"><mat-icon>download</mat-icon> Download</button>
        @if (!r.is_primary) { <button mat-button (click)="primary(r)">Make primary</button> }
        <button mat-button (click)="parse(r)"><mat-icon>auto_awesome</mat-icon> Parse</button>
        <button mat-button (click)="importIt(r)" [disabled]="r.parse_status !== 'PARSED'">Import to profile</button>
        <button mat-button color="warn" (click)="remove(r)">Delete</button>
      </mat-card-actions>
      @if (parsed()[r.id]; as p) {
        <mat-card-content>
          @if (p.parse_error) { <p class="bad-text">{{ p.parse_error }}</p> }
          @if (p.extraction; as x) {
            <p><b>Method:</b> {{ p.parse_method }} · <b>Skills found:</b> {{ x.skills.length }} · <b>Roles:</b> {{ x.experience.length }}
              · <b>Education:</b> {{ x.education.length }}</p>
            @for (w of x.warnings; track w) { <p class="muted small">⚠ {{ w }}</p> }
          }
        </mat-card-content>
      }
    </mat-card>
  } @empty { <p>No resume yet: upload one to get started.</p> }

  <h2>Tailored resumes</h2>
  <p class="muted">Built per job from your verified profile: relevant skills and achievements first, nothing invented.
    Created automatically in "Job-specific resume" mode, or from a job's page.</p>
  <table mat-table [dataSource]="generated()" class="full">
    <ng-container matColumnDef="file"><th mat-header-cell *matHeaderCellDef>File</th><td mat-cell *matCellDef="let g">{{ g.filename }} (v{{ g.version }})</td></ng-container>
    <ng-container matColumnDef="changes"><th mat-header-cell *matHeaderCellDef>What was emphasised</th><td mat-cell *matCellDef="let g" class="small">{{ g.changes.join(' · ') }}</td></ng-container>
    <ng-container matColumnDef="when"><th mat-header-cell *matHeaderCellDef>Created</th><td mat-cell *matCellDef="let g">{{ g.created_at | date:'short' }}</td></ng-container>
    <ng-container matColumnDef="act"><th mat-header-cell *matHeaderCellDef></th><td mat-cell *matCellDef="let g">
      <button mat-button (click)="api.open('/resumes/generated/' + g.id + '/preview')">Preview</button>
      <button mat-button (click)="api.download('/resumes/generated/' + g.id + '/download', g.filename)">PDF</button></td></ng-container>
    <tr mat-header-row *matHeaderRowDef="cols"></tr><tr mat-row *matRowDef="let row; columns: cols"></tr>
  </table>`,
})
export class ResumesComponent implements OnInit {
  api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  resumes = signal<any[]>([]);
  generated = signal<any[]>([]);
  parsed = signal<Record<string, any>>({});
  busy = signal(false);
  cols = ['file', 'changes', 'when', 'act'];

  ngOnInit(): void { this.load(); }
  load(): void {
    this.api.get('/resumes').subscribe(r => this.resumes.set(r));
    this.api.get('/resumes/generated').subscribe(r => this.generated.set(r));
  }
  upload(input: HTMLInputElement): void {
    const file = input.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    this.busy.set(true);
    this.api.upload('/resumes', form).subscribe({
      next: () => { this.notify.ok('Uploaded'); this.busy.set(false); input.value = ''; this.load(); },
      error: e => { this.notify.err(e); this.busy.set(false); input.value = ''; },
    });
  }
  primary(r: any): void { this.api.patch(`/resumes/${r.id}`, { is_primary: true }).subscribe(() => this.load()); }
  parse(r: any): void {
    this.busy.set(true);
    this.api.post(`/resumes/${r.id}/parse`).subscribe({
      next: p => { this.parsed.update(m => ({ ...m, [r.id]: p })); this.busy.set(false); this.load(); },
      error: e => { this.notify.err(e); this.busy.set(false); },
    });
  }
  importIt(r: any): void {
    this.api.post(`/resumes/${r.id}/import`).subscribe({
      next: res => {
        const n = Object.values(res.summary.created as Record<string, number>).reduce((a, b) => a + b, 0);
        this.notify.ok(`Imported ${n} item(s) as unverified: review them on your Profile page`);
      },
      error: e => this.notify.err(e),
    });
  }
  remove(r: any): void {
    if (!confirm(`Delete ${r.original_filename}? This cannot be undone.`)) return;
    this.api.delete(`/resumes/${r.id}`).subscribe({ next: () => this.load(), error: e => this.notify.err(e) });
  }
}
