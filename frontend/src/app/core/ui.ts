import { inject, Injectable } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { errorText } from './api.service';

/** Shared Material imports for pages. */
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatChipsModule } from '@angular/material/chips';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatTableModule } from '@angular/material/table';
import { MatTabsModule } from '@angular/material/tabs';
import { MatTooltipModule } from '@angular/material/tooltip';

export const UI = [CommonModule, FormsModule, RouterLink, MatButtonModule, MatCardModule, MatCheckboxModule, MatChipsModule,
  MatExpansionModule, MatFormFieldModule, MatIconModule, MatInputModule, MatProgressBarModule, MatSelectModule,
  MatSlideToggleModule, MatTableModule, MatTabsModule, MatTooltipModule];

@Injectable({ providedIn: 'root' })
export class Notify {
  private snack = inject(MatSnackBar);
  ok(msg: string): void { this.snack.open(msg, 'OK', { duration: 3500 }); }
  err(e: any): void { this.snack.open(errorText(e), 'Close', { duration: 8000, panelClass: 'snack-error' }); }
}

export const STATUS_COLORS: Record<string, string> = {
  APPLIED: 'good', OFFER_RECEIVED: 'good', INTERVIEW_SCHEDULED: 'good', SHORTLISTED: 'good',
  PENDING_APPROVAL: 'warn', NEEDS_INPUT: 'warn', ASSISTED: 'warn', NEEDS_REVIEW: 'warn', READY_TO_APPLY: 'info',
  APPLICATION_FAILED: 'bad', REJECTED: 'bad', CANCELLED: 'muted', AUTO_APPLY: 'good', NEEDS_APPROVAL: 'warn',
  USER_ASSISTED: 'info', BLOCKED: 'bad',
};

export function pretty(s: string | null | undefined): string {
  return (s ?? '').replace(/_/g, ' ').toLowerCase().replace(/^./, c => c.toUpperCase());
}
export function csv(list: string[] | null | undefined): string { return (list ?? []).join(', '); }
export function fromCsv(text: string): string[] { return text.split(',').map(s => s.trim()).filter(Boolean); }
