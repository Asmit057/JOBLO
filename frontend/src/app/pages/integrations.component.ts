import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { Notify, pretty, UI } from '../core/ui';

@Component({
  selector: 'app-integrations',
  standalone: true,
  imports: [UI],
  template: `
  <h1>Integrations</h1>
  <mat-tab-group>
    <mat-tab label="Job sources">
      <p class="muted pad">Each source runs independently. Job sites without an open API are never scraped:
        LinkedIn/Naukri/Indeed/Foundit jobs come from your own job-alert emails, and you apply to them yourself.</p>
      <table mat-table [dataSource]="sources()" class="full">
        <ng-container matColumnDef="name"><th mat-header-cell *matHeaderCellDef>Source</th><td mat-cell *matCellDef="let s">
          <b>{{ s.name }}</b><div class="small muted">{{ s.description }}</div>
          @if (!s.configured) { <div class="small bad-text">{{ s.configuration_hint }}</div> }</td></ng-container>
        <ng-container matColumnDef="health"><th mat-header-cell *matHeaderCellDef>Health</th><td mat-cell *matCellDef="let s">
          {{ pretty(s.health) }}<div class="small muted">{{ s.your_last_status ? pretty(s.your_last_status) : '' }} {{ s.your_last_run_at | date:'short' }}</div></td></ng-container>
        <ng-container matColumnDef="on"><th mat-header-cell *matHeaderCellDef>Discover</th><td mat-cell *matCellDef="let s">
          <mat-slide-toggle [checked]="s.enabled" (change)="toggle(s, 'enabled', $event.checked)"></mat-slide-toggle></td></ng-container>
        <ng-container matColumnDef="auto"><th mat-header-cell *matHeaderCellDef>Auto-apply</th><td mat-cell *matCellDef="let s">
          @if (s.auto_apply_supported) { <mat-slide-toggle [checked]="s.auto_apply_enabled" (change)="toggle(s, 'auto_apply_enabled', $event.checked)"></mat-slide-toggle> }
          @else { <span class="small muted">assisted only</span> }</td></ng-container>
        <tr mat-header-row *matHeaderRowDef="scols"></tr><tr mat-row *matRowDef="let row; columns: scols"></tr>
      </table>
    </mat-tab>

    <mat-tab label="Companies">
      <div class="pad">
        <div class="inline">
          <mat-form-field appearance="outline"><mat-label>Careers page or board URL</mat-label><input matInput [(ngModel)]="detectUrl" name="du"></mat-form-field>
          <button mat-stroked-button (click)="detect()">Detect board</button>
          <button mat-button (click)="seed()">Add starter list</button>
        </div>
        @if (detected(); as d) { <p class="small">{{ d.message }} @for (b of d.boards; track b.board_token) {
          <button mat-button (click)="c.ats_type = b.ats_type; c.board_token = b.board_token">Use {{ b.ats_type }}/{{ b.board_token }}</button> }</p> }
        <div class="inline">
          <mat-form-field appearance="outline"><mat-label>Company</mat-label><input matInput [(ngModel)]="c.name" name="cn"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Type</mat-label>
            <mat-select [(ngModel)]="c.ats_type" name="ct">@for (t of atsTypes; track t) { <mat-option [value]="t">{{ t }}</mat-option> }</mat-select></mat-form-field>
          @if (c.ats_type === 'careers_page') {
            <mat-form-field appearance="outline"><mat-label>Careers URL</mat-label><input matInput [(ngModel)]="c.careers_url" name="cu"></mat-form-field>
          } @else { <mat-form-field appearance="outline"><mat-label>Board token</mat-label><input matInput [(ngModel)]="c.board_token" name="cb"></mat-form-field> }
          <button mat-flat-button color="primary" (click)="addCompany()">Add</button>
        </div>
        <table mat-table [dataSource]="companies()" class="full">
          <ng-container matColumnDef="name"><th mat-header-cell *matHeaderCellDef>Company</th><td mat-cell *matCellDef="let x"><b>{{ x.name }}</b>
            <div class="small muted">{{ x.ats_type }} · {{ x.board_token || x.careers_url }}</div></td></ng-container>
          <ng-container matColumnDef="status"><th mat-header-cell *matHeaderCellDef>Status</th><td mat-cell *matCellDef="let x">
            {{ pretty(x.status) }} @if (x.last_job_count !== null) { · {{ x.last_job_count }} jobs }
            @if (x.last_error) { <div class="small bad-text">{{ x.last_error }}</div> }</td></ng-container>
          <ng-container matColumnDef="on"><th mat-header-cell *matHeaderCellDef>Active</th><td mat-cell *matCellDef="let x">
            <mat-slide-toggle [checked]="x.enabled" (change)="toggleCompany(x, $event.checked)"></mat-slide-toggle></td></ng-container>
          <ng-container matColumnDef="del"><th mat-header-cell *matHeaderCellDef></th><td mat-cell *matCellDef="let x">
            <button mat-icon-button (click)="removeCompany(x)" aria-label="Remove"><mat-icon>delete</mat-icon></button></td></ng-container>
          <tr mat-header-row *matHeaderRowDef="ccols"></tr><tr mat-row *matRowDef="let row; columns: ccols"></tr>
        </table>
      </div>
    </mat-tab>

    <mat-tab label="Email">
      <div class="pad">
        <p class="muted">Read-only access to your inbox: job-alert emails (LinkedIn, Naukri, Indeed, Foundit) and company replies.
          With sending on, "email your CV" applications and notifications are sent from this account. For Gmail, use an App Password.</p>
        <div class="form-grid">
          <mat-form-field appearance="outline"><mat-label>IMAP host</mat-label><input matInput [(ngModel)]="e.imap_host" name="ih" placeholder="imap.gmail.com"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>IMAP port</mat-label><input matInput type="number" [(ngModel)]="e.imap_port" name="ip"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Email address</mat-label><input matInput [(ngModel)]="e.username" name="eu"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>App password</mat-label><input matInput type="password" [(ngModel)]="e.password" name="ep" autocomplete="new-password"
            [placeholder]="hasEmail() ? 'unchanged unless you type a new one' : ''"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Folder</mat-label><input matInput [(ngModel)]="e.folder" name="ef"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>Look back (days)</mat-label><input matInput type="number" [(ngModel)]="e.lookback_days" name="el"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>SMTP host (for sending)</mat-label><input matInput [(ngModel)]="e.smtp_host" name="sh" placeholder="smtp.gmail.com"></mat-form-field>
          <mat-form-field appearance="outline"><mat-label>SMTP port</mat-label><input matInput type="number" [(ngModel)]="e.smtp_port" name="sp"></mat-form-field>
        </div>
        <mat-slide-toggle [(ngModel)]="e.send_enabled" name="se">Allow sending (email applications &amp; notifications)</mat-slide-toggle>
        <div class="actions" style="margin-top:12px"><button mat-flat-button color="primary" (click)="saveEmail()">Save</button>
          @if (hasEmail()) { <button mat-stroked-button (click)="testEmail()">Test login</button>
            <button mat-button color="warn" (click)="disconnect()">Disconnect</button> }</div>
      </div>
    </mat-tab>
  </mat-tab-group>`,
  styles: [`.pad { padding: 16px 0; }`],
})
export class IntegrationsComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  sources = signal<any[]>([]);
  companies = signal<any[]>([]);
  detected = signal<any>(null);
  hasEmail = signal(false);
  scols = ['name', 'health', 'on', 'auto'];
  ccols = ['name', 'status', 'on', 'del'];
  atsTypes = ['greenhouse', 'lever', 'ashby', 'smartrecruiters', 'workable', 'careers_page'];
  detectUrl = '';
  c: any = { name: '', ats_type: 'greenhouse', board_token: '', careers_url: '' };
  e: any = { imap_host: 'imap.gmail.com', imap_port: 993, username: '', password: '', folder: 'INBOX', lookback_days: 7,
    smtp_host: '', smtp_port: 465, smtp_security: 'SSL', send_enabled: false };

  ngOnInit(): void {
    this.load();
    this.api.get('/integrations/email').subscribe({ next: r => { this.e = { ...this.e, ...r, password: '' }; this.hasEmail.set(true); }, error: () => {} });
  }
  load(): void {
    this.api.get('/sources').subscribe(r => this.sources.set(r));
    this.api.get('/companies').subscribe(r => this.companies.set(r));
  }
  toggle(s: any, field: string, value: boolean): void { this.api.patch(`/sources/${s.key}`, { [field]: value }).subscribe(() => this.load()); }
  detect(): void { this.api.post('/companies/detect', { careers_url: this.detectUrl }).subscribe({ next: r => this.detected.set(r), error: e => this.notify.err(e) }); }
  seed(): void { this.api.post('/companies/seed').subscribe(() => this.load()); }
  addCompany(): void {
    const body: any = { name: this.c.name, ats_type: this.c.ats_type };
    if (this.c.ats_type === 'careers_page') body.careers_url = this.c.careers_url; else body.board_token = this.c.board_token;
    this.api.post('/companies', body).subscribe({ next: () => { this.c = { ...this.c, name: '', board_token: '', careers_url: '' }; this.load(); }, error: e => this.notify.err(e) });
  }
  toggleCompany(x: any, on: boolean): void { this.api.patch(`/companies/${x.id}`, { enabled: on }).subscribe(() => this.load()); }
  removeCompany(x: any): void { this.api.delete(`/companies/${x.id}`).subscribe(() => this.load()); }
  saveEmail(): void {
    if (!this.e.password) { this.notify.ok('Enter your app password to save'); return; }
    const body = { ...this.e };
    delete body.password_set; delete body.last_checked_at; delete body.last_error;
    if (!body.smtp_host) body.smtp_host = null;
    this.api.put('/integrations/email', body).subscribe({ next: () => { this.notify.ok('Saved'); this.hasEmail.set(true); this.e.password = ''; }, error: e => this.notify.err(e) });
  }
  testEmail(): void { this.api.post('/integrations/email/test').subscribe(r => r.ok ? this.notify.ok('Login works') : this.notify.err({ message: r.error })); }
  disconnect(): void { this.api.delete('/integrations/email').subscribe(() => { this.hasEmail.set(false); this.notify.ok('Disconnected'); }); }
}
