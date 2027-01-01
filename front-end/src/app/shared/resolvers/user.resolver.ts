import { Injectable } from '@angular/core';
import { RedirectCommand, Resolve, Router } from '@angular/router';
import { map, Observable, of } from 'rxjs';
import { San11PlatformServiceService } from 'src/app/service/san11-platform-service.service';
import { loadUser } from 'src/app/utils/user_util';
import { GetUserRequest, User } from 'src/proto/san11-platform.pb';

@Injectable({
  providedIn: 'root'
})
export class UserResolver implements Resolve<User | RedirectCommand> {

  constructor(
    private san11Service: San11PlatformServiceService,
    private router: Router,
  ) { }

  resolve(): Observable<User | RedirectCommand> {
    // Settings require the private profile. An expired session still gets a
    // successful, public GetUser response, without any preferences.
    const userId = loadUser().userId;
    const signIn = new RedirectCommand(this.router.parseUrl('/signin'));
    if (!userId || userId === '0' || !localStorage.getItem('sid')) return of(signIn);
    return this.san11Service.getUser(new GetUserRequest({
      name: `users/${userId}`,
    })).pipe(map(user => user.settings?.notification ? user : signIn));
  }
}
