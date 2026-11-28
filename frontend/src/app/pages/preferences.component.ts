import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { csv, fromCsv, Notify, pretty, UI } from '../core/ui';

@Component({
  selector: 'app-preferences',
  standalone: true,
  imports: [UI],
  template: `
  <div class="page-head"><h1>Job preferences</h1></div>
  @if (loaded()) {
    <mat-card><mat-card-content class="form-grid">
      <mat-form-field appearance="outline" class="wide"><mat-label>Desired job titles</mat-label>
        <input matInput [(ngModel)]="t.desired_titles" name="titles"><mat-hint>Comma separated, e.g. Backend Engineer, Python Developer</mat-hint></mat-form-field>
      <mat-form-field appearance="outline" class="wide"><mat-label>Preferred locations</mat-label>
        <input matInput [(ngModel)]="t.preferred_locations" name="locs"><mat-hint>e.g. Bengaluru, Pune, Remote</mat-hint></mat-form-field>
      <mat-form-field appearance="outline"><mat-label>Markets</mat-label>
        <input matInput [(ngModel)]="t.markets" name="markets"><mat-hint>Country codes and/or REMOTE (e.g. IN, REMOTE)</mat-hint></mat-form-field>
      <mat-form-field appearance="outline"><mat-label>Remote roles also accepted from</mat-label>
        <input matInput [(ngModel)]="t.remote_countries" name="rc"><mat-hint>e.g. US, GB, DE, FR (on-site there stays excluded)</mat-hint></mat-form-field>
      <mat-form-field appearance="outline"><mat-label>Work style</mat-label>
        <mat-select [(ngModel)]="p.remote_preference" name="rp">@for (o of remote; track o) { <mat-option [value]="o">{{ pretty(o) }}</mat-option> }</mat-select></mat-form-field>
      <mat-form-field appearance="outline"><mat-label>Employment types</mat-label>
        <mat-select multiple [(ngModel)]="p.employment_types" name="et">@for (o of types; track o) { <mat-option [value]="o">{{ pretty(o) }}</mat-option> }</mat-select></mat-form-field>
      <mat-form-field appearance="outline"><mat-label>Minimum salary (yearly)</mat-label><input matInput type="number" [(ngModel)]="p.min_salary" name="ms"></mat-form-field>
      <mat-form-field appearance="outline"><mat-label>Salary currency</mat-label><input matInput [(ngModel)]="p.salary_currency" name="cur"></mat-form-field>
      <mat-form-field appearance="outline" class="wide"><mat-label>Keywords</mat-label><input matInput [(ngModel)]="t.keywords" name="kw"></mat-form-field>
      <mat-form-field appearance="outline" class="wide"><mat-label>Exclude keywords</mat-label><input matInput [(ngModel)]="t.excluded_keywords" name="xkw"></mat-form-field>
      <mat-form-field appearance="outline" class="wide"><mat-label>Exclude companies</mat-label><input matInput [(ngModel)]="t.excluded_companies" name="xc"></mat-form-field>
    </mat-card-content>
    <mat-card-actions><button mat-flat-button color="primary" (click)="save()">Save preferences</button></mat-card-actions></mat-card>
  }`,
})
export class PreferencesComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  loaded = signal(false);
  p: any = {};
  t: Record<string, string> = {};
  lists = ['desired_titles', 'preferred_locations', 'markets', 'remote_countries', 'keywords', 'excluded_keywords', 'excluded_companies'];
  remote = ['ANY', 'REMOTE', 'HYBRID', 'ONSITE'];
  types = ['FULL_TIME', 'PART_TIME', 'CONTRACT', 'INTERNSHIP', 'FREELANCE'];

  ngOnInit(): void {
    this.api.get('/preferences').subscribe(p => {
      this.p = p;
      this.t = Object.fromEntries(this.lists.map(k => [k, csv(p[k])]));
      this.loaded.set(true);
    });
  }
  save(): void {
    const body: any = { remote_preference: this.p.remote_preference, employment_types: this.p.employment_types,
      min_salary: this.p.min_salary || null, salary_currency: (this.p.salary_currency || 'INR').toUpperCase() };
    for (const k of this.lists) body[k] = fromCsv(this.t[k] ?? '');
    this.api.patch('/preferences', body).subscribe({ next: () => this.notify.ok('Preferences saved: they apply to the next search'), error: e => this.notify.err(e) });
  }
}
