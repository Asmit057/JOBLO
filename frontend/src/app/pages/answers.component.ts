import { Component, inject, OnInit, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { Notify, pretty, UI } from '../core/ui';

@Component({
  selector: 'app-answers',
  standalone: true,
  imports: [UI],
  template: `
  <div class="page-head"><div><h1>Answer Bank</h1><p class="page-sub">Verified answers to screening questions. Forms are filled only from here and your verified profile.</p></div>
    <div class="actions"><button mat-stroked-button (click)="suggest()"><mat-icon>auto_fix_high</mat-icon> Draft answers from my profile</button></div>
  </div>
  <p class="muted">Auto-apply fills screening questions only from verified answers here (or your verified profile).
    An unknown required question pauses the application and asks you; your answer is saved here.</p>

  <mat-card>
    <mat-card-content class="form-grid">
      <mat-form-field appearance="outline" class="wide"><mat-label>Question</mat-label><input matInput [(ngModel)]="q" name="q"></mat-form-field>
      <mat-form-field appearance="outline" class="wide"><mat-label>Answer</mat-label><input matInput [(ngModel)]="a" name="a"></mat-form-field>
      <mat-form-field appearance="outline"><mat-label>Category</mat-label>
        <mat-select [(ngModel)]="cat" name="cat">@for (c of cats; track c) { <mat-option [value]="c">{{ pretty(c) }}</mat-option> }</mat-select></mat-form-field>
    </mat-card-content>
    <mat-card-actions><button mat-flat-button color="primary" (click)="add()">Add answer</button></mat-card-actions>
  </mat-card>

  <mat-card>
    <mat-card-content>
      <div class="inline"><mat-form-field appearance="outline" class="wide"><mat-label>Test: what would auto-apply answer?</mat-label>
        <input matInput [(ngModel)]="probe" name="probe" (keyup.enter)="lookup()"></mat-form-field>
        <button mat-stroked-button (click)="lookup()">Check</button></div>
      @if (found(); as f) { <p>{{ f.match ? ('→ "' + f.match.answer + '" (similarity ' + f.score + '%)') : 'No verified answer: the application would pause and ask you.' }}</p> }
    </mat-card-content>
  </mat-card>

  <table mat-table [dataSource]="answers()" class="full">
    <ng-container matColumnDef="q"><th mat-header-cell *matHeaderCellDef>Question</th><td mat-cell *matCellDef="let x">{{ x.question }}</td></ng-container>
    <ng-container matColumnDef="a"><th mat-header-cell *matHeaderCellDef>Answer</th><td mat-cell *matCellDef="let x">
      <input class="cell-input" [(ngModel)]="x.answer" (change)="save(x)" [name]="'a' + x.id"></td></ng-container>
    <ng-container matColumnDef="v"><th mat-header-cell *matHeaderCellDef>Status</th><td mat-cell *matCellDef="let x">
      @if (x.is_verified) { <span class="pill good">verified</span> } @else {
        <button mat-stroked-button (click)="confirmIt(x)">Confirm</button> }</td></ng-container>
    <ng-container matColumnDef="s"><th mat-header-cell *matHeaderCellDef>Source</th><td mat-cell *matCellDef="let x" class="small">{{ pretty(x.source) }}</td></ng-container>
    <ng-container matColumnDef="d"><th mat-header-cell *matHeaderCellDef></th><td mat-cell *matCellDef="let x">
      <button mat-icon-button (click)="remove(x)" aria-label="Delete"><mat-icon>delete</mat-icon></button></td></ng-container>
    <tr mat-header-row *matHeaderRowDef="cols"></tr><tr mat-row *matRowDef="let row; columns: cols"></tr>
  </table>`,
  styles: [`.cell-input { border: 1px solid #d9e2ec; border-radius: 4px; padding: 4px 6px; width: 100%; font: inherit; }`],
})
export class AnswersComponent implements OnInit {
  private api = inject(ApiService);
  private notify = inject(Notify);
  pretty = pretty;
  answers = signal<any[]>([]);
  found = signal<any>(null);
  q = ''; a = ''; cat = 'OTHER'; probe = '';
  cats = ['NOTICE_PERIOD', 'SALARY', 'WORK_AUTHORIZATION', 'RELOCATION', 'EXPERIENCE', 'LOCATION', 'AVAILABILITY', 'CONTACT', 'OTHER'];
  cols = ['q', 'a', 'v', 's', 'd'];

  ngOnInit(): void { this.load(); }
  load(): void { this.api.get('/answers').subscribe(r => this.answers.set(r)); }
  add(): void {
    this.api.post('/answers', { question: this.q, answer: this.a, category: this.cat }).subscribe({
      next: () => { this.q = this.a = ''; this.load(); }, error: e => this.notify.err(e),
    });
  }
  save(x: any): void { this.api.patch(`/answers/${x.id}`, { answer: x.answer }).subscribe({ next: () => this.load(), error: e => this.notify.err(e) }); }
  confirmIt(x: any): void { this.api.patch(`/answers/${x.id}`, { is_verified: true }).subscribe(() => this.load()); }
  remove(x: any): void { this.api.delete(`/answers/${x.id}`).subscribe(() => this.load()); }
  suggest(): void {
    this.api.post('/answers/suggest-from-profile').subscribe({
      next: r => { this.notify.ok(`${r.length} draft answer(s) added: confirm them before they are used`); this.load(); },
      error: e => this.notify.err(e),
    });
  }
  lookup(): void { this.api.get('/answers/lookup', { question: this.probe }).subscribe({ next: r => this.found.set(r), error: e => this.notify.err(e) }); }
}
