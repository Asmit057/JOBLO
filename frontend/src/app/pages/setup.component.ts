import { BreakpointObserver } from '@angular/cdk/layout';
import { STEPPER_GLOBAL_OPTIONS } from '@angular/cdk/stepper';
import { Component, inject, OnInit, signal, ViewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatSliderModule } from '@angular/material/slider';
import { MatStepper, MatStepperModule } from '@angular/material/stepper';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService, errorText } from '../core/api.service';
import { ChipsInputComponent } from '../core/chips-input.component';
import { Notify, UI } from '../core/ui';

type ItemSection = 'experience' | 'education' | 'projects' | 'certifications';

interface AnswerDef { key: string; question: string; category: string; label: string; hint: string; quick: string[]; }

const ANSWERS: AnswerDef[] = [
  { key: 'notice', category: 'NOTICE_PERIOD', question: 'What is your notice period?', label: 'Notice period',
    hint: 'How soon you can join', quick: ['Immediately available', '15 days', '30 days', '60 days', '90 days'] },
  { key: 'salary', category: 'SALARY', question: 'What is your expected annual CTC?', label: 'Expected salary (per year)',
    hint: 'e.g. 18 LPA, or ₹18,00,000 per year', quick: [] },
  { key: 'auth', category: 'WORK_AUTHORIZATION', label: 'Work authorization',
    question: 'Are you legally authorized to work in this country, and will you need visa sponsorship?',
    hint: 'Pick the line that is true for you, or write your own',
    quick: ['Authorized to work in India. Will need visa sponsorship for other countries.',
      'Authorized to work in India, no sponsorship needed. Open to remote roles worldwide.'] },
  { key: 'relocate', category: 'RELOCATION', question: 'Are you willing to relocate?', label: 'Willing to relocate?',
    hint: 'Used when a form asks about relocation', quick: ['Yes', 'No', 'Open to discussing it'] },
];

@Component({
  selector: 'app-setup',
  standalone: true,
  imports: [UI, ChipsInputComponent, MatStepperModule, MatSliderModule],
  providers: [{ provide: STEPPER_GLOBAL_OPTIONS, useValue: { showError: true, displayDefaultIndicatorType: false } }],
  template: `
  <div class="page-head">
    <div><h1>Set up LOJOB</h1>
      <p class="page-sub">Five quick steps, about 3 minutes. After this, LOJOB searches and applies for you.</p></div>
    <a mat-button routerLink="/dashboard">Skip for now</a>
  </div>

  @if (!loaded()) { <mat-progress-bar mode="indeterminate" /> } @else {
  <mat-card class="wizard"><mat-card-content>
  <mat-stepper #stepper [linear]="false" [orientation]="small() ? 'vertical' : 'horizontal'" [selectedIndex]="startAt">

    <!-- 1. Resume -->
    <mat-step [completed]="!!resume()" label="Resume">
      <ng-template matStepLabel>Resume</ng-template>
      <div class="step">
        <h2>Upload your resume</h2>
        <p class="muted">We read it to fill in your profile. The original file is stored encrypted, exactly as uploaded.</p>
        @if (resume(); as r) {
          <div class="done-box"><mat-icon>task</mat-icon>
            <div><b>{{ r.original_filename }}</b><div class="muted small">This is the resume LOJOB will use.</div></div>
            <button mat-stroked-button (click)="file.click()" [disabled]="busy()">Upload a different file</button></div>
        } @else {
          <div class="drop" [class.over]="dragOver()" (click)="file.click()" (dragover)="$event.preventDefault(); dragOver.set(true)"
               (dragleave)="dragOver.set(false)" (drop)="onDrop($event)">
            <mat-icon>cloud_upload</mat-icon>
            <div><b>Drop your resume here</b> or click to choose a file</div>
            <div class="muted small">PDF or DOCX, up to 5 MB</div>
          </div>
        }
        <input #file type="file" accept=".pdf,.docx" hidden (change)="pick(file)">
        @if (busy()) { <div class="status"><mat-progress-bar mode="indeterminate" /><span class="muted">{{ status() }}</span></div> }
        @if (found(); as f) { <div class="found"><mat-icon>auto_awesome</mat-icon><span>{{ f }}</span></div> }
        <div class="nav"><span></span>
          <button mat-flat-button color="primary" matStepperNext [disabled]="!resume() || busy()">Continue</button></div>
      </div>
    </mat-step>

    <!-- 2. Details -->
    <mat-step [completed]="profileVerified()" label="Your details">
      <ng-template matStepLabel>Your details</ng-template>
      <div class="step">
        <h2>Check your details</h2>
        <p class="muted">Applications only ever use details you have confirmed here. Fix anything that's wrong.</p>
        <div class="form-grid">
          <mat-form-field><mat-label>Full name</mat-label><input matInput [(ngModel)]="pf.full_name" name="fn" required></mat-form-field>
          <mat-form-field><mat-label>Email for employers</mat-label><input matInput type="email" [(ngModel)]="pf.contact_email" name="ce" required></mat-form-field>
          <mat-form-field><mat-label>Phone</mat-label><input matInput [(ngModel)]="pf.phone" name="ph" required placeholder="+91 98765 43210"></mat-form-field>
          <mat-form-field><mat-label>Current city</mat-label><input matInput [(ngModel)]="pf.current_location" name="loc" required placeholder="e.g. Pune"></mat-form-field>
          <mat-form-field><mat-label>Total experience (years)</mat-label><input matInput type="number" min="0" step="0.5" [(ngModel)]="pf.total_experience_years" name="exp" required></mat-form-field>
          <mat-form-field><mat-label>Current job title</mat-label><input matInput [(ngModel)]="pf.current_designation" name="des"></mat-form-field>
          <mat-form-field><mat-label>Current company</mat-label><input matInput [(ngModel)]="pf.current_company" name="co"></mat-form-field>
          <mat-form-field><mat-label>Notice period (days)</mat-label><input matInput type="number" min="0" [(ngModel)]="pf.notice_period_days" name="np"></mat-form-field>
          <app-chips-input class="wide" label="Skills" placeholder="Add a skill and press Enter"
            hint="Remove anything you don't really have; add what's missing" [(values)]="skillNames" />
        </div>

        @if (pendingItems().length) {
          <h3 class="sub">From your resume</h3>
          <p class="muted small">Untick anything that's wrong. Unticked items are removed from your profile.</p>
          <div class="items">
            @for (it of pendingItems(); track it.id) {
              <mat-checkbox [(ngModel)]="it.keep" [name]="'k' + it.id">
                <span class="pill info">{{ it.sectionLabel }}</span> {{ it.text }}</mat-checkbox>
            }
          </div>
        }
        @if (detailsError()) { <div class="error-box"><mat-icon>error_outline</mat-icon><span>{{ detailsError() }}</span></div> }
        <div class="nav"><button mat-button matStepperPrevious>Back</button>
          <button mat-flat-button color="primary" (click)="saveDetails()" [disabled]="busy()">Confirm and continue</button></div>
      </div>
    </mat-step>

    <!-- 3. Preferences -->
    <mat-step [completed]="(prefs.desired_titles ?? []).length > 0" label="Jobs you want">
      <ng-template matStepLabel>Jobs you want</ng-template>
      <div class="step">
        <h2>What jobs should we find?</h2>
        <p class="muted">Job titles matter most: they decide what's searched and how each job is scored.</p>
        <div class="form-grid">
          <app-chips-input class="wide" label="Job titles" placeholder="e.g. Backend Engineer, then press Enter"
            hint="Add 2 to 5 related titles" [(values)]="prefs.desired_titles" />
          @if (titleSuggestions().length) {
            <div class="wide suggest"><span class="muted small">Suggested from your resume:</span>
              @for (t of titleSuggestions(); track t) { <button mat-stroked-button class="chip-btn" (click)="addTitle(t)"><mat-icon>add</mat-icon>{{ t }}</button> }
            </div>
          }
          <app-chips-input label="Markets" [upper]="true" placeholder="IN, REMOTE"
            hint="Countries for on-site jobs, plus REMOTE" [(values)]="prefs.markets" />
          <app-chips-input label="Remote jobs also accepted from" [upper]="true" placeholder="US, GB, DE, FR"
            hint="Remote roles limited to these countries" [(values)]="prefs.remote_countries" />
          <app-chips-input label="Preferred cities" placeholder="e.g. Bengaluru, Pune" hint="Jobs here score higher"
            [(values)]="prefs.preferred_locations" />
          <mat-form-field><mat-label>Work style</mat-label>
            <mat-select [(ngModel)]="prefs.remote_preference" name="rp">
              <mat-option value="ANY">Any (remote, hybrid or on-site)</mat-option><mat-option value="REMOTE">Remote only</mat-option>
              <mat-option value="HYBRID">Hybrid</mat-option><mat-option value="ONSITE">On-site</mat-option>
            </mat-select></mat-form-field>
        </div>
        <div class="nav"><button mat-button matStepperPrevious>Back</button>
          <button mat-flat-button color="primary" (click)="savePrefs()" [disabled]="busy() || !(prefs.desired_titles ?? []).length">Save and continue</button></div>
      </div>
    </mat-step>

    <!-- 4. Answers -->
    <mat-step [completed]="answersDone()" label="Screening answers">
      <ng-template matStepLabel>Screening answers</ng-template>
      <div class="step">
        <h2>Answers to common questions</h2>
        <p class="muted">Application forms ask these all the time. Saving them now means fewer applications stop to ask you.</p>
        <div class="stack">
          @for (a of answerDefs; track a.key) {
            <div>
              <mat-form-field class="full"><mat-label>{{ a.label }}</mat-label>
                <input matInput [(ngModel)]="answers[a.key]" [name]="'a' + a.key"><mat-hint>{{ a.hint }}</mat-hint></mat-form-field>
              @if (a.quick.length) {
                <div class="quick">@for (q of a.quick; track q) {
                  <button mat-stroked-button class="chip-btn" [class.sel]="answers[a.key] === q" (click)="answers[a.key] = q">{{ q }}</button> }</div>
              }
            </div>
          }
        </div>
        <div class="nav"><button mat-button matStepperPrevious>Back</button>
          <span class="actions"><button mat-button matStepperNext>Skip</button>
            <button mat-flat-button color="primary" (click)="saveAnswers()" [disabled]="busy()">Save and continue</button></span></div>
      </div>
    </mat-step>

    <!-- 5. Automation -->
    <mat-step label="Automation">
      <ng-template matStepLabel>Automation</ng-template>
      <div class="step">
        <h2>How should LOJOB apply?</h2>
        <h3 class="sub">Which resume should we send?</h3>
        <div class="options">
          <button class="option" [class.sel]="st.resume_mode === 'JOB_SPECIFIC_RESUME'" (click)="st.resume_mode = 'JOB_SPECIFIC_RESUME'">
            <mat-icon>auto_fix_high</mat-icon><b>Tailored for each job</b>
            <span class="muted small">Reorders your verified skills and experience to fit each job. Nothing is made up.</span></button>
          <button class="option" [class.sel]="st.resume_mode === 'SAME_RESUME'" (click)="st.resume_mode = 'SAME_RESUME'">
            <mat-icon>description</mat-icon><b>My original file</b>
            <span class="muted small">Sends the file you uploaded, exactly as it is.</span></button>
        </div>

        <h3 class="sub">Only apply to good matches</h3>
        <div class="row">
          <mat-slide-toggle [(ngModel)]="st.job_filtering_enabled" name="jf">Apply only when the match score is at least</mat-slide-toggle>
          <b class="score">{{ st.minimum_match_score }}%</b>
        </div>
        <mat-slider min="40" max="95" step="5" [disabled]="!st.job_filtering_enabled" class="full" discrete>
          <input matSliderThumb [(ngModel)]="st.minimum_match_score" name="mms"></mat-slider>
        <p class="muted small">70% is a good start. Lower it if you get too few applications.</p>

        <div class="form-grid">
          <mat-form-field><mat-label>Applications per day</mat-label>
            <input matInput type="number" min="1" max="100" [(ngModel)]="st.daily_application_limit" name="dal">
            <mat-hint>Up to 100</mat-hint></mat-form-field>
        </div>

        <div class="practice">
          <mat-slide-toggle [(ngModel)]="st.dry_run_mode" name="dry"><b>Practice mode first</b> (recommended)</mat-slide-toggle>
          <p class="muted small">LOJOB fills in applications and takes screenshots but submits nothing. Check a few under
            Applications, then turn practice mode off in Auto-Apply Settings to apply for real.</p>
        </div>

        @if (blockers().length) {
          <div class="error-box"><mat-icon>error_outline</mat-icon>
            <span>Still needed before anything is applied: {{ blockers().join('; ') }}</span></div>
        }
        <div class="nav"><button mat-button matStepperPrevious>Back</button>
          <button mat-flat-button color="primary" (click)="finish()" [disabled]="busy()"><mat-icon>rocket_launch</mat-icon> Finish and find jobs</button></div>
      </div>
    </mat-step>
  </mat-stepper>
  </mat-card-content></mat-card>
  }`,
  styles: [`
    .wizard .mat-mdc-card-content { padding: 8px 8px 16px !important; }
    .step { padding: 8px 8px 0; max-width: 860px; }
    .step h2 { margin: 8px 0 4px; }
    .sub { margin: 22px 0 8px; }
    .drop { margin-top: 16px; border: 2px dashed #c9d1e0; border-radius: 14px; padding: 36px 16px; text-align: center; cursor: pointer;
      display: grid; gap: 6px; justify-items: center; background: #fafbfe; transition: border-color .15s, background .15s; }
    .drop:hover, .drop.over { border-color: var(--jb-primary); background: var(--jb-primary-soft); }
    .drop mat-icon { font-size: 40px; width: 40px; height: 40px; color: var(--jb-primary); }
    .done-box, .found, .error-box { display: flex; align-items: center; gap: 12px; margin-top: 16px; padding: 14px 16px; border-radius: 12px; }
    .done-box { background: var(--jb-good-soft); } .done-box mat-icon { color: var(--jb-good); } .done-box div { flex: 1; }
    .found { background: var(--jb-info-soft); color: var(--jb-info); }
    .error-box { background: var(--jb-bad-soft); color: var(--jb-bad); }
    .status { margin-top: 16px; display: grid; gap: 6px; }
    .nav { display: flex; justify-content: space-between; align-items: center; margin-top: 24px; padding-top: 16px; border-top: 1px solid var(--jb-border); }
    .items { display: grid; gap: 4px; }
    .items .pill { margin-right: 6px; }
    .suggest, .quick { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .quick { margin: -4px 0 8px; }
    .chip-btn { border-radius: 999px !important; height: 32px; font-size: 13px; }
    .chip-btn.sel { background: var(--jb-primary-soft); border-color: var(--jb-primary); color: var(--jb-primary); }
    .options { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; }
    .option { text-align: left; display: grid; gap: 6px; padding: 16px; border-radius: 12px; border: 1.5px solid var(--jb-border);
      background: #fff; cursor: pointer; font: inherit; color: inherit; }
    .option mat-icon { color: var(--jb-muted); }
    .option.sel { border-color: var(--jb-primary); background: var(--jb-primary-soft); }
    .option.sel mat-icon { color: var(--jb-primary); }
    .row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
    .score { font-size: 18px; color: var(--jb-primary); }
    mat-slider { width: 100%; max-width: 480px; display: block; margin: 0; }
    .practice { margin-top: 8px; padding: 14px 16px; border-radius: 12px; background: var(--jb-warn-soft); }
    .practice p { margin: 6px 0 0; }
  `],
})
export class SetupComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  private router = inject(Router);
  @ViewChild('stepper') stepper?: MatStepper;

  answerDefs = ANSWERS;
  loaded = signal(false);
  busy = signal(false);
  status = signal('');
  dragOver = signal(false);
  small = signal(false);
  resume = signal<any>(null);
  found = signal<string>('');
  profileVerified = signal(false);
  detailsError = signal('');
  pendingItems = signal<{ id: string; section: ItemSection; sectionLabel: string; text: string; keep: boolean }[]>([]);
  titleSuggestions = signal<string[]>([]);
  answersDone = signal(false);
  blockers = signal<string[]>([]);
  startAt = 0;

  pf: any = {};
  skills: { id: string; name: string }[] = [];
  skillNames: string[] = [];
  prefs: any = {};
  answers: Record<string, string> = {};
  private existingAnswers: any[] = [];
  st: any = {};

  constructor() {
    inject(BreakpointObserver).observe('(max-width: 760px)').pipe(takeUntilDestroyed()).subscribe(r => this.small.set(r.matches));
  }

  async ngOnInit(): Promise<void> {
    try {
      const [resumes, prefs, st] = await Promise.all([
        firstValueFrom(this.api.get<any[]>('/resumes')), firstValueFrom(this.api.get('/preferences')),
        firstValueFrom(this.api.get('/settings')),
      ]);
      this.resume.set(resumes.find(r => r.is_primary) ?? resumes[0] ?? null);
      this.prefs = prefs;
      for (const k of ['desired_titles', 'markets', 'remote_countries', 'preferred_locations']) this.prefs[k] = this.prefs[k] ?? [];
      this.st = st;
      if (!this.st.job_filtering_enabled && this.st.minimum_match_score < 70) this.st.minimum_match_score = 70;
      this.st.job_filtering_enabled = true;
      await Promise.all([this.loadProfile(), this.loadAnswers(), this.loadReadiness()]);
      this.startAt = !this.resume() ? 0 : !this.profileVerified() ? 1 : !this.prefs.desired_titles.length ? 2 : !this.answersDone() ? 3 : 4;
    } catch (e) {
      this.notify.err(e);
    }
    this.loaded.set(true);
  }

  // ---------- Step 1: resume ----------
  onDrop(e: DragEvent): void {
    e.preventDefault();
    this.dragOver.set(false);
    const f = e.dataTransfer?.files?.[0];
    if (f) this.processFile(f);
  }
  pick(input: HTMLInputElement): void {
    const f = input.files?.[0];
    input.value = '';
    if (f) this.processFile(f);
  }

  private async processFile(file: File): Promise<void> {
    this.busy.set(true);
    this.found.set('');
    try {
      this.status.set('Uploading your resume…');
      const form = new FormData();
      form.append('file', file);
      form.append('make_primary', 'true');
      let r: any;
      try {
        r = await firstValueFrom(this.api.upload('/resumes', form));
      } catch (e: any) {
        const existing = e?.status === 409 ? e.error?.detail?.resume_id : null;  // same file uploaded before
        if (!existing) throw e;
        r = await firstValueFrom(this.api.patch(`/resumes/${existing}`, { is_primary: true }));
      }
      this.resume.set(r);
      this.status.set('Reading your resume…');
      const parsed: any = await firstValueFrom(this.api.post(`/resumes/${r.id}/parse`));
      if (parsed.parse_status !== 'PARSED') {
        this.found.set(parsed.parse_status === 'NO_TEXT'
          ? "We couldn't read text from this file (it may be a scanned image). Fill in your details in the next step."
          : 'We could not read this file automatically. Fill in your details in the next step.');
      } else {
        this.status.set('Adding the details to your profile…');
        const imp: any = await firstValueFrom(this.api.post(`/resumes/${r.id}/import`));
        const c = imp.summary?.created ?? {};
        const parts = [['skills', 'skill'], ['experience', 'job'], ['education', 'education entry'], ['projects', 'project'], ['certifications', 'certification']]
          .filter(([k]) => c[k]).map(([k, label]) => `${c[k]} ${label}${c[k] === 1 ? '' : (label.endsWith('y') ? '' : 's')}`.replace('entrys', 'entries'));
        this.found.set(parts.length ? `Found ${parts.join(', ')}. Check them in the next step.` : 'Resume read. Check your details in the next step.');
      }
      await this.loadProfile();
      setTimeout(() => this.stepper?.next());
    } catch (e) {
      this.notify.err(e);
    }
    this.busy.set(false);
  }

  // ---------- Step 2: details ----------
  private async loadProfile(): Promise<void> {
    const [p, pending] = await Promise.all([
      firstValueFrom(this.api.get('/profile')), firstValueFrom(this.api.get('/profile/pending-review')),
    ]);
    this.pf = p;
    this.profileVerified.set(!!p.is_verified);
    this.skills = (p.skills ?? []).map((s: any) => ({ id: s.id, name: s.name }));
    this.skillNames = this.skills.map(s => s.name);
    const labels: Record<ItemSection, string> = { experience: 'Job', education: 'Education', projects: 'Project', certifications: 'Certificate' };
    const items: any[] = [];
    for (const section of ['experience', 'education', 'projects', 'certifications'] as ItemSection[]) {
      for (const i of pending[section] ?? []) items.push({ id: i.id, section, sectionLabel: labels[section], text: this.describe(section, i), keep: true });
    }
    this.pendingItems.set(items);
    const titles = new Set<string>();
    if (p.current_designation) titles.add(p.current_designation);
    for (const e of p.experience ?? []) if (e.title) titles.add(e.title);
    this.titleSuggestions.set([...titles].filter(t => !(this.prefs.desired_titles ?? []).includes(t)).slice(0, 5));
  }

  private describe(section: ItemSection, i: any): string {
    switch (section) {
      case 'experience': return `${i.title ?? ''}${i.company ? ' at ' + i.company : ''}`;
      case 'education': return `${i.degree ?? ''}${i.field_of_study ? ', ' + i.field_of_study : ''}${i.institution ? ' · ' + i.institution : ''}`;
      case 'projects': return i.name;
      case 'certifications': return `${i.name}${i.issuer ? ' · ' + i.issuer : ''}`;
    }
  }

  async saveDetails(): Promise<void> {
    this.busy.set(true);
    this.detailsError.set('');
    try {
      const fields = ['full_name', 'contact_email', 'phone', 'current_location', 'total_experience_years',
        'current_designation', 'current_company', 'notice_period_days'];
      const body: any = {};
      for (const f of fields) {
        const v = this.pf[f];
        if (v !== undefined && v !== null && v !== '') body[f] = typeof v === 'string' ? v.trim() : v;
      }
      await firstValueFrom(this.api.patch('/profile', body));

      // Skills: add new ones, remove deleted ones; the rest are confirmed below.
      const wanted = new Set(this.skillNames.map(s => s.toLowerCase()));
      const have = new Set(this.skills.map(s => s.name.toLowerCase()));
      await Promise.all([
        ...this.skills.filter(s => !wanted.has(s.name.toLowerCase())).map(s => firstValueFrom(this.api.delete(`/profile/skills/${s.id}`))),
        ...this.skillNames.filter(n => !have.has(n.toLowerCase())).map(name => firstValueFrom(this.api.post('/profile/skills', { name }))),
      ]);

      // Confirm everything that's still pending, except items the user unticked.
      const pending: any = await firstValueFrom(this.api.get('/profile/pending-review'));
      const keep = new Map(this.pendingItems().map(i => [i.id, i.keep]));
      const items: any[] = [];
      for (const section of ['skills', 'experience', 'education', 'projects', 'certifications']) {
        for (const i of pending[section] ?? []) items.push({ section, id: i.id, action: keep.get(i.id) === false ? 'reject' : 'verify' });
      }
      const confirm = (pending.profile_fields ?? []).map((f: any) => f.field);
      if (items.length || confirm.length) await firstValueFrom(this.api.post('/profile/review', { items, confirm_fields: confirm }));

      const v: any = await firstValueFrom(this.api.get('/profile/verification'));
      if (!v.can_verify) {
        this.detailsError.set('Please add: ' + v.missing_required_fields.map((f: string) => f.replace(/_/g, ' ')).join(', '));
      } else {
        if (!v.is_verified) await firstValueFrom(this.api.post('/profile/verify'));
        this.profileVerified.set(true);
        await this.loadProfile();
        this.prefillAnswers();
        this.stepper?.next();
      }
    } catch (e) {
      this.detailsError.set(errorText(e));
    }
    this.busy.set(false);
  }

  // ---------- Step 3: preferences ----------
  addTitle(t: string): void {
    this.prefs.desired_titles = [...(this.prefs.desired_titles ?? []), t];
    this.titleSuggestions.set(this.titleSuggestions().filter(x => x !== t));
  }

  async savePrefs(): Promise<void> {
    this.busy.set(true);
    try {
      const body: any = { remote_preference: this.prefs.remote_preference };
      for (const k of ['desired_titles', 'markets', 'remote_countries', 'preferred_locations']) body[k] = this.prefs[k] ?? [];
      await firstValueFrom(this.api.patch('/preferences', body));
      this.stepper?.next();
    } catch (e) {
      this.notify.err(e);
    }
    this.busy.set(false);
  }

  // ---------- Step 4: answers ----------
  private async loadAnswers(): Promise<void> {
    this.existingAnswers = await firstValueFrom(this.api.get<any[]>('/answers'));
    for (const a of ANSWERS) {
      const match = this.findAnswer(a);
      if (match) this.answers[a.key] = match.answer;
    }
    this.answersDone.set(['NOTICE_PERIOD', 'SALARY', 'WORK_AUTHORIZATION']
      .every(c => this.existingAnswers.some(x => x.category === c && x.is_verified)));
    this.prefillAnswers();
  }

  private findAnswer(a: AnswerDef): any {
    const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    return this.existingAnswers.find(x => norm(x.question) === norm(a.question))
      ?? this.existingAnswers.find(x => x.category === a.category && x.is_verified);
  }

  /** Fill empty answers from the user's own verified profile values (never guessed). */
  private prefillAnswers(): void {
    if (!this.answers['notice'] && this.pf.notice_period_days != null) {
      this.answers['notice'] = this.pf.notice_period_days === 0 ? 'Immediately available' : `${this.pf.notice_period_days} days`;
    }
  }

  async saveAnswers(): Promise<void> {
    this.busy.set(true);
    try {
      for (const a of ANSWERS) {
        const value = (this.answers[a.key] ?? '').trim();
        if (!value) continue;
        const existing = this.existingAnswers.find(x => x.question.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
          === a.question.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim());
        if (existing) {
          await firstValueFrom(this.api.patch(`/answers/${existing.id}`, { answer: value, is_verified: true }));
        } else {
          await firstValueFrom(this.api.post('/answers', { question: a.question, answer: value, category: a.category }));
        }
      }
      await this.loadAnswers();
      await this.loadReadiness();
      this.stepper?.next();
    } catch (e) {
      this.notify.err(e);
    }
    this.busy.set(false);
  }

  // ---------- Step 5: automation ----------
  private async loadReadiness(): Promise<void> {
    const r: any = await firstValueFrom(this.api.get('/settings/readiness'));
    this.blockers.set(r.checks.filter((c: any) => c.level === 'blocker').map((c: any) => c.message));
  }

  async finish(): Promise<void> {
    this.busy.set(true);
    try {
      const limit = Math.max(1, Math.min(100, Number(this.st.daily_application_limit) || 50));
      await firstValueFrom(this.api.patch('/settings', {
        resume_mode: this.st.resume_mode, job_filtering_enabled: this.st.job_filtering_enabled,
        minimum_match_score: this.st.minimum_match_score, daily_limit_enabled: true, daily_application_limit: limit,
        dry_run_mode: this.st.dry_run_mode, automation_paused: false,
      }));
      await this.loadReadiness();
      if (this.blockers().length) {
        this.notify.ok('Settings saved. Finish the steps marked in red to start applying');
      } else {
        try {
          await firstValueFrom(this.api.post('/jobs/discover'));
        } catch (e: any) {
          if (e?.status !== 409) throw e;  // 409: the background scheduler is already searching, which is what we want
        }
        this.notify.ok('All set! LOJOB is searching for jobs now. Results appear on the dashboard in a few minutes');
        this.router.navigateByUrl('/dashboard');
      }
    } catch (e) {
      this.notify.err(e);
    }
    this.busy.set(false);
  }
}
