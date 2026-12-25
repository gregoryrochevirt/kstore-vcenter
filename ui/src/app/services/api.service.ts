import { HttpClient, HttpErrorResponse, HttpHeaders } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { SdkService } from './sdk.service';

/** API du serveur du plugin (à travers le proxy de vCenter) ; chaque appel porte la session du vSphere Client. */
@Injectable({ providedIn: 'root' })
export class ApiService {
  constructor(private http: HttpClient, private sdk: SdkService) {}

  private async entetes(): Promise<HttpHeaders> {
    return new HttpHeaders({
      'X-Kvcp-Session': await this.sdk.jetonSession(),
      'X-Kvcp-Vc': await this.sdk.guidVcenter(),
    });
  }

  /** URL relative à la page (servie par le proxy de vCenter sous …/kvcp/ui/) : l'API est sous …/kvcp/api/. */
  private url(chemin: string): string {
    return new URL('../api' + chemin, document.baseURI).toString();
  }

  async get<T = any>(chemin: string, params: any = {}): Promise<T> {
    try {
      return await firstValueFrom(this.http.get<T>(this.url(chemin), { headers: await this.entetes(), params }));
    } catch (e) { throw erreur(e); }
  }

  async post<T = any>(chemin: string, corps: any = {}): Promise<T> {
    try {
      return await firstValueFrom(this.http.post<T>(this.url(chemin), corps, { headers: await this.entetes() }));
    } catch (e) { throw erreur(e); }
  }

  async put<T = any>(chemin: string, corps: any = {}): Promise<T> {
    try {
      return await firstValueFrom(this.http.put<T>(this.url(chemin), corps, { headers: await this.entetes() }));
    } catch (e) { throw erreur(e); }
  }

  async delete<T = any>(chemin: string): Promise<T> {
    try {
      return await firstValueFrom(this.http.delete<T>(this.url(chemin), { headers: await this.entetes() }));
    } catch (e) { throw erreur(e); }
  }

  async televerser(nom: string, fichier: File, progression: (p: number) => void): Promise<any> {
    const h = await this.entetes();
    return new Promise((res, rej) => {
      const x = new XMLHttpRequest();
      x.open('POST', this.url('/ova?nom=' + encodeURIComponent(nom)));
      h.keys().forEach(k => x.setRequestHeader(k, h.get(k) || ''));
      x.setRequestHeader('Content-Type', 'application/octet-stream');
      x.upload.onprogress = e => e.lengthComputable && progression(Math.round(e.loaded * 100 / e.total));
      x.onload = () => x.status < 300 ? res(JSON.parse(x.responseText)) :
        rej(new Error(safeDetail(x.responseText) || ('HTTP ' + x.status)));
      x.onerror = () => rej(new Error('réseau'));
      x.send(fichier);
    });
  }
}

export class ErreurApi extends Error {
  constructor(message: string, public statut: number, public donnees: any) { super(message); }
}

function safeDetail(t: string): string {
  try { return JSON.parse(t).detail; } catch { return t.substring(0, 300); }
}

export function erreur(e: any): ErreurApi {
  if (e instanceof HttpErrorResponse) {
    const d = e.error && typeof e.error === 'object' ? e.error : {};
    return new ErreurApi(d.detail || e.message, e.status, d);
  }
  return new ErreurApi(String(e?.message || e), 0, {});
}
