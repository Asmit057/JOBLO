import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { ChipsInputComponent } from '../core/chips-input.component';
import { Notify, pretty, UI } from '../core/ui';

@Component({
  selector: 'app-preferences',
  standalone: true,
  imports: [UI, ChipsInputComponent],
  template: `
  <div class="page-head">
    <div><h1>Job preferences</h1>
      <p class="page-sub">Tell JOBLO what to look for. These drive job search and the match score.</p></div>
    <button mat-flat-button color="primary" (click)="save()" [disabled]="saving() || !loaded()"><mat-icon>save</mat-icon> Save preferences</button>
  </div>

  @if (loaded()) {
    <mat-card><mat-card-content>
      <div class="section-head"><div class="icon"><mat-icon>search</mat-icon></div>
        <div><h3>What you're looking for</h3><p>Job titles are the most important setting: they decide which roles are searched and how well each one matches.</p></div></div>
      <div class="form-grid">
        <app-chips-input class="wide" label="Desired job titles" placeholder="e.g. Backend Engineer, then press Enter"
          hint="Add several related titles to widen the search" [(values)]="p.desired_titles" />
        <app-chips-input class="wide" label="Keywords (optional)" placeholder="e.g. Python, fintech"
          hint="Extra terms that make a job more relevant" [(values)]="p.keywords" />
      </div>
    </mat-card-content></mat-card>

    <mat-card><mat-card-content>
      <div class="section-head"><div class="icon"><mat-icon>public</mat-icon></div>
        <div><h3>Where you want to work</h3><p>On-site and hybrid roles are kept only in your markets. Remote roles can also come from the countries you list.</p></div></div>
      <div class="form-grid two">
        <app-chips-input label="Markets" placeholder="IN, REMOTE" [upper]="true"
          hint="Country codes, plus REMOTE for remote roles open to you" [(values)]="p.markets" />
        <app-chips-input label="Remote roles also accepted from" placeholder="US, GB, DE, FR" [upper]="true"
          hint="Remote jobs limited to these countries are kept (on-site jobs there are not)" [(values)]="p.remote_countries" />
        <app-chips-input label="Preferred cities" placeholder="e.g. Bengaluru, Pune"
          hint="Jobs in these cities score higher" [(values)]="p.preferred_locations" />
        <mat-form-field><mat-label>Work style</mat-label>
          <mat-select [(ngModel)]="p.remote_preference" name="rp">
            @for (o of remote; track o.value) { <mat-option [value]="o.value">{{ o.label }}</mat-option> }
          </mat-select><mat-hint>Which kind of role you prefer</mat-hint></mat-form-field>
      </div>
    </mat-card-content></mat-card>

    <mat-card><mat-card-content>
      <div class="section-head"><div class="icon"><mat-icon>payments</mat-icon></div>
        <div><h3>Job type &amp; pay</h3><p>Salary is compared only when a job states pay in the same currency.</p></div></div>
      <div class="form-grid">
        <mat-form-field><mat-label>Employment types</mat-label>
          <mat-select multiple [(ngModel)]="p.employment_types" name="et">
            @for (o of types; track o) { <mat-option [value]="o">{{ pretty(o) }}</mat-option> }
          </mat-select></mat-form-field>
        <mat-form-field><mat-label>Minimum salary per year</mat-label>
          <input matInput type="number" min="0" [(ngModel)]="p.min_salary" name="ms">
          <span matTextSuffix>{{ p.salary_currency || 'INR' }}</span>
          <mat-hint>Leave empty for no minimum</mat-hint></mat-form-field>
        <mat-form-field><mat-label>Currency</mat-label>
          <mat-select [(ngModel)]="p.salary_currency" name="cur">
            @for (c of currencies; track c) { <mat-option [value]="c">{{ c }}</mat-option> }
          </mat-select></mat-form-field>
      </div>
    </mat-card-content></mat-card>

    <mat-card><mat-card-content>
      <div class="section-head"><div class="icon tone-bad"><mat-icon>block</mat-icon></div>
        <div><h3>Never show me</h3><p>Jobs matching these are skipped completely.</p></div></div>
      <div class="form-grid two">
        <app-chips-input label="Exclude keywords" placeholder="e.g. unpaid, sales" [(values)]="p.excluded_keywords" />
        <app-chips-input label="Exclude companies" placeholder="Company name" [(values)]="p.excluded_companies" />
      </div>
    </mat-card-content></mat-card>

    <div class="save-bar">
      <span class="muted small">Changes apply from the next job search.</span>
      <button mat-flat-button color="primary" (click)="save()" [disabled]="saving()"><mat-icon>save</mat-icon> Save preferences</button>
    </div>
  } @else { <mat-progress-bar mode="indeterminate" /> }`,
})
export class PreferencesComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  loaded = signal(false);
  saving = signal(false);
  p: any = {};
  lists = ['desired_titles', 'preferred_locations', 'markets', 'remote_countries', 'keywords', 'excluded_keywords', 'excluded_companies'];
  remote = [
    { value: 'ANY', label: 'Any (remote, hybrid or on-site)' }, { value: 'REMOTE', label: 'Remote only' },
    { value: 'HYBRID', label: 'Hybrid' }, { value: 'ONSITE', label: 'On-site' },
  ];
  types = ['FULL_TIME', 'PART_TIME', 'CONTRACT', 'INTERNSHIP', 'FREELANCE'];
  currencies = ['INR', 'USD', 'EUR', 'GBP'];

  ngOnInit(): void {
    this.api.get('/preferences').subscribe(p => {
      for (const k of this.lists) p[k] = p[k] ?? [];
      p.salary_currency = p.salary_currency || 'INR';
      this.p = p;
      this.loaded.set(true);
    });
  }

  save(): void {
    const body: any = { remote_preference: this.p.remote_preference, employment_types: this.p.employment_types,
      min_salary: this.p.min_salary || null, salary_currency: this.p.salary_currency || 'INR' };
    for (const k of this.lists) body[k] = this.p[k] ?? [];
    this.saving.set(true);
    this.api.patch('/preferences', body).subscribe({
      next: () => { this.saving.set(false); this.notify.ok('Preferences saved. They apply from the next job search'); },
      error: e => { this.saving.set(false); this.notify.err(e); },
    });
  }
}
