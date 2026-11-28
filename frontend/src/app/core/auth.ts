import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, tap, throwError } from 'rxjs';
import { ApiService } from './api.service';

const KEY = 'lojob.tokens';
const OLD_KEY = 'joblo.tokens'; // before the rename: read once so nobody is signed out

interface Tokens { access_token: string; refresh_token: string; }

@Injectable({ providedIn: 'root' })
export class AuthService {
  private api = inject(ApiService);
  private router = inject(Router);
  readonly loggedIn = signal<boolean>(!!this.tokens());

  tokens(): Tokens | null {
    try { return JSON.parse(localStorage.getItem(KEY) || localStorage.getItem(OLD_KEY) || 'null'); } catch { return null; }
  }
  accessToken(): string | null { return this.tokens()?.access_token ?? null; }

  login(email: string, password: string) {
    return this.api.post<Tokens>('/auth/login', { email, password }).pipe(tap(t => this.store(t)));
  }
  register(email: string, password: string, full_name: string) {
    return this.api.post('/auth/register', { email, password, full_name });
  }
  logout(): void {
    localStorage.removeItem(KEY);
    localStorage.removeItem(OLD_KEY);
    this.loggedIn.set(false);
    this.router.navigateByUrl('/login');
  }
  private store(t: Tokens): void {
    localStorage.setItem(KEY, JSON.stringify({ access_token: t.access_token, refresh_token: t.refresh_token }));
    this.loggedIn.set(true);
  }
}

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const token = auth.accessToken();
  const authed = token && !req.url.includes('/auth/') ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : req;
  return next(authed).pipe(catchError((err: HttpErrorResponse) => {
    if (err.status === 401 && !req.url.includes('/auth/')) auth.logout();
    return throwError(() => err);
  }));
};

export const authGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  return auth.loggedIn() ? true : inject(Router).createUrlTree(['/login']);
};
