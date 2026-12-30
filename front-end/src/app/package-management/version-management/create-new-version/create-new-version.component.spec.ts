import { FormBuilder } from '@angular/forms';
import { EMPTY, of, Subject, throwError } from 'rxjs';
import { Binary, Version } from 'src/proto/san11-platform.pb';
import { CreateNewVersionComponent } from './create-new-version.component';

describe('CreateNewVersionComponent', () => {
  let component: CreateNewVersionComponent;
  let createBinary: jasmine.Spy;
  let close: jasmine.Spy;
  let upload: jasmine.Spy;
  let complete: jasmine.Spy;
  let confirm: jasmine.Spy;

  beforeEach(() => {
    const api = jasmine.createSpyObj('api', ['createBinary']);
    const interaction = jasmine.createSpyObj('interaction', { confirm: of(true) });
    const dialogRef = jasmine.createSpyObj('dialogRef', { close: undefined, backdropClick: EMPTY });
    const uploads = jasmine.createSpyObj('uploads', ['upload']);
    const progress = jasmine.createSpyObj('progress', ['loading', 'complete']);
    createBinary = api.createBinary;
    close = dialogRef.close;
    upload = uploads.upload;
    complete = progress.complete;
    confirm = interaction.confirm;
    component = new CreateNewVersionComponent(
      {
        latestVersions: { stable: new Version({ major: '1', minor: '1', patch: '0' }) },
        acceptFileType: '.zip', parent: 'categories/2/packages/1',
        categoryId: '2', tag: 'stable', tags: ['stable'],
      },
      jasmine.createSpyObj('dialog', ['open']),
      api,
      jasmine.createSpyObj('notifications', ['success', 'warn']),
      interaction,
      dialogRef,
      uploads,
      new FormBuilder(),
      jasmine.createSpyObj('editor', ['configEditor']),
      progress,
    );
    component.ngOnInit();
    component.newBinaryForm.patchValue({
      desc: '<p>更新说明</p>', cloudDiskFileUrl: 'https://example.org/mod', cloudDiskFileCode: 'test',
    });
  });

  afterEach(() => component.ngOnDestroy());

  it('preserves the draft on rejection and closes only after a successful manual retry', () => {
    const draft = component.newBinaryForm.value;
    createBinary.and.returnValues(
      throwError(() => ({ statusCode: 9, statusMessage: '版本号重复' })),
      of(new Binary()),
    );
    component.onNewBinaryFormSubmit();
    expect(close).not.toHaveBeenCalled();
    expect(component.newBinaryForm.value).toEqual(draft);
    expect(component.publishStatusText).toContain('版本号重复');
    expect(component.publishing).toBeFalse();
    expect(complete).toHaveBeenCalledTimes(1);

    component.updatePatch({ value: '2' });
    component.onNewBinaryFormSubmit();
    const binary = createBinary.calls.mostRecent().args[0].binary;
    expect(binary.tag).toBe('stable');
    expect(binary.version.patch).toBe('2');
    expect(binary.description).toBe(draft.desc);
    expect(binary.cloudDiskFile.code).toBe('test');
    expect(close).toHaveBeenCalledOnceWith({ data: 'updated' });
    expect(complete).toHaveBeenCalledTimes(2);
  });

  it('blocks repeat submits and dismissal while waiting, and never auto-retries a lost response', () => {
    const result = new Subject<Binary>();
    createBinary.and.returnValue(result);
    component.onNewBinaryFormSubmit();
    component.onNewBinaryFormSubmit();
    component.onCancel();
    component.onKeyUp();
    expect(component.publishing).toBeTrue();
    expect(confirm).not.toHaveBeenCalled();
    result.error({ statusCode: 14 });
    expect(component.publishStatusText).toContain('核对版本');
    expect(createBinary).toHaveBeenCalledTimes(1);
    expect(close).not.toHaveBeenCalled();
    component.onCancel();
    expect(close).toHaveBeenCalledOnceWith();
  });

  it('keeps the original file but requires a fresh temporary upload after a failed publish', () => {
    component.useAwsS3 = false;
    component.newBinaryForm.patchValue({ cloudDiskFileUrl: '' });
    const file = new File(['demo'], 'demo.zip');
    component.file = file;
    upload.and.returnValue(of({ state: 'DONE', loaded: 4, total: 4, progress: 100 }));
    component.uploadTmpFile();
    const originalUri = component.tmpUrl;
    createBinary.and.returnValues(throwError(() => ({ statusCode: 5 })), of(new Binary()));
    component.onNewBinaryFormSubmit();
    expect(component.file).toBe(file);
    expect(component.tmpUrl).toBeUndefined();
    expect(component.newBinaryForm.invalid).toBeTrue();
    component.onNewBinaryFormSubmit();
    expect(createBinary).toHaveBeenCalledTimes(1);
    component.uploadTmpFile();
    expect(component.tmpUrl).not.toBe(originalUri);
    component.onNewBinaryFormSubmit();
    expect(createBinary.calls.mostRecent().args[0].binary.file.uri).toBe(component.tmpUrl);
    expect(close).toHaveBeenCalledOnceWith({ data: 'updated' });
  });
});
