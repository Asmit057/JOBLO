import { Routes } from '@angular/router';
import { authGuard } from './core/auth';
import { ShellComponent } from './shell.component';
import { LoginComponent } from './pages/login.component';

export const routes: Routes = [
  { path: 'login', component: LoginComponent },
  {
    path: '', component: ShellComponent, canActivate: [authGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      { path: 'setup', loadComponent: () => import('./pages/setup.component').then(m => m.SetupComponent) },
      { path: 'dashboard', loadComponent: () => import('./pages/dashboard.component').then(m => m.DashboardComponent) },
      { path: 'jobs', loadComponent: () => import('./pages/jobs.component').then(m => m.JobsComponent) },
      { path: 'jobs/:id', loadComponent: () => import('./pages/job-detail.component').then(m => m.JobDetailComponent) },
      { path: 'applications', loadComponent: () => import('./pages/applications.component').then(m => m.ApplicationsComponent) },
      { path: 'profile', loadComponent: () => import('./pages/profile.component').then(m => m.ProfileComponent) },
      { path: 'resumes', loadComponent: () => import('./pages/resumes.component').then(m => m.ResumesComponent) },
      { path: 'answers', loadComponent: () => import('./pages/answers.component').then(m => m.AnswersComponent) },
      { path: 'preferences', loadComponent: () => import('./pages/preferences.component').then(m => m.PreferencesComponent) },
      { path: 'settings', loadComponent: () => import('./pages/settings.component').then(m => m.SettingsComponent) },
      { path: 'integrations', loadComponent: () => import('./pages/integrations.component').then(m => m.IntegrationsComponent) },
      { path: 'notifications', loadComponent: () => import('./pages/notifications.component').then(m => m.NotificationsComponent) },
      { path: 'history', loadComponent: () => import('./pages/history.component').then(m => m.HistoryComponent) },
    ],
  },
  { path: '**', redirectTo: '' },
];
