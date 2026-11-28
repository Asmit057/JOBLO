import { Component, inject, OnInit, signal } from '@angular/core';
import { forkJoin } from 'rxjs';
import { ApiService } from '../core/api.service';
import { csv, fromCsv, Notify, pretty, UI } from '../core/ui';

type Section = 'skills' | 'experience' | 'education' | 'projects' | 'certifications';

@Component({
  selector: 'app-profile',
  standalone: true,
  imports: [UI],
  template: `
  <div class="page-head"><div><h1>Candidate profile</h1><p class="page-sub">Your verified details. Automation only ever uses what you have verified.</p></div>
    @if (status(); as s) {
      <div class="actions">
        <span class="pill {{ s.is_verified ? 'good' : 'warn' }}">{{ s.is_verified ? 'Verified' : 'Not verified' }}</span>
        <button mat-flat-button color="primary" (click)="verify()" [disabled]="!s.can_verify">Verify profile</button>
      </div>
    }
  </div>
  @if (status(); as s) {
    @if (!s.can_verify && !s.is_verified) {
      <p class="muted">Automation only uses verified data.
        @if (s.missing_required_fields.length) { Missing: {{ s.missing_required_fields.join(', ') }}. }
        @if (totalUnverified(s)) { {{ totalUnverified(s) }} item(s) from your resume still need review below. }</p>
    }
  }

  @if (pending(); as p) {
    @if (p.profile_fields.length || pendingItems(p).length) {
      <mat-card class="review">
        <mat-card-header><mat-card-title>Review imported details</mat-card-title>
          <mat-card-subtitle>Extracted from your resume: confirm, fix or reject each one</mat-card-subtitle></mat-card-header>
        <mat-card-content>
          @for (f of p.profile_fields; track f.field) {
            <div class="row"><b>{{ pretty(f.field) }}:</b> {{ f.value }}
              <button mat-button (click)="review([], [f.field], [])">Confirm</button>
              <button mat-button color="warn" (click)="review([], [], [f.field])">Clear</button></div>
          }
          @for (it of pendingItems(p); track it.item.id) {
            <div class="row"><span class="pill info">{{ it.section }}</span> {{ label(it.section, it.item) }}
              <button mat-button (click)="review([{ section: it.section, id: it.item.id, action: 'verify' }], [], [])">Verify</button>
              <button mat-button color="warn" (click)="review([{ section: it.section, id: it.item.id, action: 'reject' }], [], [])">Reject</button></div>
          }
          <button mat-stroked-button (click)="verifyAll(p)">Verify everything listed</button>
        </mat-card-content>
      </mat-card>
    }
  }

  @if (profile(); as pr) {
    <mat-card>
      <mat-card-header><mat-card-title>Details</mat-card-title></mat-card-header>
      <mat-card-content class="form-grid">
        @for (f of fields; track f.key) {
          <mat-form-field appearance="outline"><mat-label>{{ f.label }}</mat-label>
            <input matInput [type]="f.type || 'text'" [(ngModel)]="form[f.key]" [name]="f.key"></mat-form-field>
        }
        <mat-form-field appearance="outline" class="wide"><mat-label>Summary</mat-label>
          <textarea matInput rows="3" [(ngModel)]="form['summary']" name="summary"></textarea></mat-form-field>
      </mat-card-content>
      <mat-card-actions><button mat-flat-button color="primary" (click)="save()">Save details</button></mat-card-actions>
    </mat-card>

    <mat-card>
      <mat-card-header><mat-card-title>Skills</mat-card-title></mat-card-header>
      <mat-card-content>
        <mat-chip-set>
          @for (s of pr.skills; track s.id) {
            <mat-chip [class.unverified]="!s.is_verified" (removed)="remove('skills', s.id)">{{ s.name }}
              @if (s.years_experience) { · {{ s.years_experience }}y }
              <button matChipRemove><mat-icon>cancel</mat-icon></button></mat-chip>
          }
        </mat-chip-set>
        <div class="inline">
          <mat-form-field appearance="outline"><mat-label>Add skills (comma separated)</mat-label>
            <input matInput [(ngModel)]="newSkills" name="newSkills" (keyup.enter)="addSkills()"></mat-form-field>
          <button mat-stroked-button (click)="addSkills()">Add</button>
        </div>
      </mat-card-content>
    </mat-card>

    @for (sec of sections; track sec.key) {
      <mat-card>
        <mat-card-header><mat-card-title>{{ sec.title }}</mat-card-title></mat-card-header>
        <mat-card-content>
          @for (item of pr[sec.key]; track item.id) {
            <div class="row"><span [class.unverified-text]="!item.is_verified">{{ label(sec.key, item) }}</span>
              @if (!item.is_verified) { <span class="pill warn">unverified</span> }
              <button mat-icon-button (click)="remove(sec.key, item.id)" aria-label="Delete"><mat-icon>delete</mat-icon></button></div>
          } @empty { <p class="muted">Nothing added yet.</p> }
          <mat-expansion-panel>
            <mat-expansion-panel-header>Add {{ sec.single }}</mat-expansion-panel-header>
            <div class="form-grid">
              @for (f of sec.fields; track f.key) {
                <mat-form-field appearance="outline"><mat-label>{{ f.label }}</mat-label>
                  <input matInput [type]="f.type || 'text'" [(ngModel)]="drafts[sec.key][f.key]" [name]="sec.key + f.key"></mat-form-field>
              }
            </div>
            <button mat-stroked-button (click)="add(sec.key)">Add {{ sec.single }}</button>
          </mat-expansion-panel>
        </mat-card-content>
      </mat-card>
    }
  }`,
  styles: [`.review { border-left: 4px solid #ffb300; } .row { display: flex; align-items: center; gap: 8px; padding: 2px 0; }
    .unverified { opacity: .6; } .unverified-text { color: #8d6e63; }`],
})
export class ProfileComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  profile = signal<any>(null);
  status = signal<any>(null);
  pending = signal<any>(null);
  form: Record<string, any> = {};
  newSkills = '';
  fields = [
    { key: 'full_name', label: 'Full name' }, { key: 'contact_email', label: 'Email', type: 'email' },
    { key: 'phone', label: 'Phone' }, { key: 'current_location', label: 'Current location' },
    { key: 'total_experience_years', label: 'Total experience (years)', type: 'number' },
    { key: 'current_designation', label: 'Current designation' }, { key: 'current_company', label: 'Current company' },
    { key: 'current_salary', label: 'Current salary (yearly)', type: 'number' },
    { key: 'expected_salary_min', label: 'Expected salary min', type: 'number' },
    { key: 'expected_salary_max', label: 'Expected salary max', type: 'number' },
    { key: 'salary_currency', label: 'Currency (e.g. INR)' }, { key: 'notice_period_days', label: 'Notice period (days)', type: 'number' },
    { key: 'linkedin_url', label: 'LinkedIn URL' }, { key: 'github_url', label: 'GitHub URL' }, { key: 'portfolio_url', label: 'Portfolio URL' },
  ];
  sections: { key: Section; title: string; single: string; fields: { key: string; label: string; type?: string }[] }[] = [
    { key: 'experience', title: 'Experience', single: 'role', fields: [
      { key: 'company', label: 'Company' }, { key: 'title', label: 'Title' }, { key: 'location', label: 'Location' },
      { key: 'start_date', label: 'Start', type: 'date' }, { key: 'end_date', label: 'End (blank if current)', type: 'date' },
      { key: 'description', label: 'Description' }, { key: 'achievements', label: 'Achievements (comma separated)' },
      { key: 'technologies', label: 'Technologies (comma separated)' }] },
    { key: 'education', title: 'Education', single: 'degree', fields: [
      { key: 'institution', label: 'Institution' }, { key: 'degree', label: 'Degree' }, { key: 'field_of_study', label: 'Field' },
      { key: 'start_date', label: 'Start', type: 'date' }, { key: 'end_date', label: 'End', type: 'date' }, { key: 'grade', label: 'Grade' }] },
    { key: 'projects', title: 'Projects', single: 'project', fields: [
      { key: 'name', label: 'Name' }, { key: 'description', label: 'Description' },
      { key: 'technologies', label: 'Technologies (comma separated)' }, { key: 'url', label: 'URL' }] },
    { key: 'certifications', title: 'Certifications', single: 'certification', fields: [
      { key: 'name', label: 'Name' }, { key: 'issuer', label: 'Issuer' }, { key: 'issue_date', label: 'Issued', type: 'date' },
      { key: 'credential_url', label: 'Credential URL' }] },
  ];
  drafts: Record<string, Record<string, any>> = { experience: {}, education: {}, projects: {}, certifications: {} };

  ngOnInit(): void { this.load(); }
  load(): void {
    forkJoin({ p: this.api.get('/profile'), s: this.api.get('/profile/verification'), r: this.api.get('/profile/pending-review') })
      .subscribe(({ p, s, r }) => {
        this.profile.set(p); this.status.set(s); this.pending.set(r);
        this.form = Object.fromEntries(this.fields.map(f => [f.key, p[f.key]]).concat([['summary', p.summary]]));
      });
  }
  totalUnverified(s: any): number { return Object.values(s.unverified_counts as Record<string, number>).reduce((a, b) => a + b, 0); }
  pendingItems(p: any): { section: Section; item: any }[] {
    return (['skills', 'experience', 'education', 'projects', 'certifications'] as Section[])
      .flatMap(section => (p[section] ?? []).map((item: any) => ({ section, item })));
  }
  label(section: string, i: any): string {
    switch (section) {
      case 'skills': return i.name;
      case 'experience': return `${i.title} · ${i.company}${i.start_date ? ' (' + i.start_date + ' – ' + (i.is_current ? 'present' : i.end_date ?? '') + ')' : ''}`;
      case 'education': return `${i.degree}${i.field_of_study ? ', ' + i.field_of_study : ''} · ${i.institution}`;
      case 'projects': return `${i.name}${i.technologies?.length ? ' · ' + csv(i.technologies) : ''}`;
      default: return `${i.name}${i.issuer ? ' · ' + i.issuer : ''}`;
    }
  }
  save(): void {
    const body: Record<string, any> = {};
    for (const [k, v] of Object.entries(this.form)) if (v !== null && v !== undefined && v !== '') body[k] = v;
    this.api.patch('/profile', body).subscribe({ next: () => { this.notify.ok('Saved'); this.load(); }, error: e => this.notify.err(e) });
  }
  addSkills(): void {
    const names = fromCsv(this.newSkills);
    if (!names.length) return;
    forkJoin(names.map(name => this.api.post('/profile/skills', { name }))).subscribe({
      next: () => { this.newSkills = ''; this.load(); }, error: e => { this.notify.err(e); this.load(); },
    });
  }
  add(section: Section): void {
    const d = { ...this.drafts[section] };
    for (const k of ['achievements', 'technologies']) if (typeof d[k] === 'string') d[k] = fromCsv(d[k]);
    if (section === 'experience' && !d['end_date']) d['is_current'] = true;
    for (const k of Object.keys(d)) if (d[k] === '' || d[k] === undefined) delete d[k];
    this.api.post(`/profile/${section}`, d).subscribe({
      next: () => { this.drafts[section] = {}; this.notify.ok('Added'); this.load(); }, error: e => this.notify.err(e),
    });
  }
  remove(section: Section, id: string): void {
    this.api.delete(`/profile/${section}/${id}`).subscribe({ next: () => this.load(), error: e => this.notify.err(e) });
  }
  review(items: any[], confirm: string[], reject: string[]): void {
    this.api.post('/profile/review', { items, confirm_fields: confirm, reject_fields: reject })
      .subscribe({ next: () => this.load(), error: e => this.notify.err(e) });
  }
  verifyAll(p: any): void {
    const items = this.pendingItems(p).map(x => ({ section: x.section, id: x.item.id, action: 'verify' }));
    this.review(items, p.profile_fields.map((f: any) => f.field), []);
  }
  verify(): void {
    this.api.post('/profile/verify').subscribe({ next: () => { this.notify.ok('Profile verified'); this.load(); }, error: e => this.notify.err(e) });
  }
}
