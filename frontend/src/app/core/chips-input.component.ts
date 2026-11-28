import { COMMA, ENTER } from '@angular/cdk/keycodes';
import { Component, input, model } from '@angular/core';
import { MatChipInputEvent, MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';

/** A list of short values (titles, countries, companies…) edited as chips: type, then Enter or comma. */
@Component({
  selector: 'app-chips-input',
  standalone: true,
  imports: [MatFormFieldModule, MatChipsModule, MatIconModule],
  template: `
  <mat-form-field class="full">
    <mat-label>{{ label() }}</mat-label>
    <mat-chip-grid #grid [attr.aria-label]="label()">
      @for (v of values() ?? []; track v) {
        <mat-chip-row (removed)="remove(v)">{{ v }}
          <button matChipRemove [attr.aria-label]="'Remove ' + v"><mat-icon>cancel</mat-icon></button>
        </mat-chip-row>
      }
      <input [placeholder]="(values() ?? []).length ? '' : placeholder()" [matChipInputFor]="grid"
        [matChipInputSeparatorKeyCodes]="separators" [matChipInputAddOnBlur]="true"
        (matChipInputTokenEnd)="add($event)" (paste)="paste($event)">
    </mat-chip-grid>
    @if (hint()) { <mat-hint>{{ hint() }}</mat-hint> }
  </mat-form-field>`,
  styles: [`:host { display: block; } .full { width: 100%; }`],
})
export class ChipsInputComponent {
  label = input('');
  placeholder = input('Type and press Enter');
  hint = input('');
  upper = input(false);
  values = model<string[] | null>([]);
  readonly separators = [ENTER, COMMA];

  add(e: MatChipInputEvent): void {
    this.addAll(e.value.split(','));
    e.chipInput.clear();
  }

  paste(e: ClipboardEvent): void {
    const text = e.clipboardData?.getData('text') ?? '';
    if (/[,\n]/.test(text)) {
      e.preventDefault();
      this.addAll(text.split(/[,\n]/));
    }
  }

  remove(v: string): void { this.values.set((this.values() ?? []).filter(x => x !== v)); }

  private addAll(items: string[]): void {
    const current = [...(this.values() ?? [])];
    for (const raw of items) {
      const v = this.upper() ? raw.trim().toUpperCase() : raw.trim();
      if (v && !current.some(c => c.toLowerCase() === v.toLowerCase())) current.push(v);
    }
    this.values.set(current);
  }
}
