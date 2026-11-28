import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { Notify, pretty, UI } from '../core/ui';

@Component({
  selector: 'app-notifications',
  standalone: true,
  imports: [UI],
  template: `
  <div class="page-head"><div><h1>Notifications</h1><p class="page-sub">Matches, applications, replies and anything waiting on you.</p></div>
    <div class="actions">
      <mat-slide-toggle [(ngModel)]="unreadOnly" (change)="load()" name="uo">Unread only</mat-slide-toggle>
      <button mat-stroked-button (click)="summary()">Daily summary now</button>
      <button mat-button (click)="readAll()">Mark all read</button>
    </div>
  </div>
  @for (n of items(); track n.id) {
    <mat-card class="note" [class.unread]="!n.read_at" (click)="read(n)">
      <mat-card-header><mat-icon mat-card-avatar>{{ icons[n.type] || 'notifications' }}</mat-icon>
        <mat-card-title>{{ n.title }}</mat-card-title>
        <mat-card-subtitle>{{ pretty(n.type) }} · {{ n.created_at | date:'medium' }}
          @if (n.email_status) { · email {{ pretty(n.email_status) }} }</mat-card-subtitle></mat-card-header>
      <mat-card-content><pre class="body">{{ n.body }}</pre></mat-card-content>
    </mat-card>
  } @empty { <p class="muted">Nothing here yet.</p> }`,
  styles: [`.note { cursor: pointer; } .unread { border-left: 4px solid #3f51b5; }
    .body { white-space: pre-wrap; font-family: inherit; margin: 0; }`],
})
export class NotificationsComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  items = signal<any[]>([]);
  unreadOnly = false;
  icons: Record<string, string> = { DAILY_SUMMARY: 'today', HIGH_MATCH: 'star', APPLICATION_SUBMITTED: 'check_circle',
    APPLICATION_FAILED: 'error', ACTION_REQUIRED: 'pending_actions', INTERVIEW: 'event', STATUS_UPDATE: 'mark_email_unread' };

  ngOnInit(): void { this.load(); }
  load(): void { this.api.get('/notifications', { unread_only: this.unreadOnly, limit: 100 }).subscribe(r => this.items.set(r)); }
  read(n: any): void { if (!n.read_at) this.api.post(`/notifications/${n.id}/read`).subscribe(() => this.load()); }
  readAll(): void { this.api.post('/notifications/read-all').subscribe(() => this.load()); }
  summary(): void { this.api.post('/notifications/daily-summary').subscribe(r => { this.notify.ok(r.created ? 'Summary created' : 'Already created today'); this.load(); }); }
}
