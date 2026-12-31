import { CommonModule } from '@angular/common';
import { AngularMaterialModule } from 'src/app/angular-material.module';
import { CKEditorModule } from '@ckeditor/ckeditor5-angular';
import { Component, ElementRef, HostListener, Inject, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { FormBuilder, FormGroup, NgForm, ReactiveFormsModule, ValidationErrors, ValidatorFn, Validators } from '@angular/forms';
import { Observable, Subscription, finalize, from, switchMap, throwIfEmpty, timeout } from 'rxjs';
import { ProgressService } from 'src/app/progress.service';
import { EditorService } from 'src/app/service/editor.service';
import { isValidUrl } from 'src/app/utils/url_util';
import { isAdmin } from 'src/app/utils/user_util';
import { v4 as uuid } from 'uuid';
import { Binary, CloudDiskFile, CreateBinaryRequest, File, Version } from "../../../../proto/san11-platform.pb";
import { TextInputDialogComponent } from "../../../common/components/text-input-dialog/text-input-dialog.component";
import { GlobalConstants } from "../../../common/global-constants";
import { NotificationService } from "../../../common/notification.service";
import { InteractionService } from "../../../common/interaction.service";
import { San11PlatformServiceService } from "../../../service/san11-platform-service.service";
import { Upload } from '../../../service/upload';
import { UploadService } from "../../../service/upload.service";
import { increment } from "../../../utils/number_util";
import {
  MatDialog,
  MAT_DIALOG_DATA,
  MatDialogRef,
} from '@angular/material/dialog';


export interface VersionData {
  latestVersions,
  acceptFileType: string,
  parent: string,
  categoryId: string,
  tag: string,
  tags: string[]
}
@Component({
  standalone: true,
  imports: [CommonModule, AngularMaterialModule, ReactiveFormsModule, CKEditorModule],
  providers: [EditorService],
  selector: 'app-create-new-version',
  templateUrl: './create-new-version.component.html',
  styleUrls: ['./create-new-version.component.css']
})
export class CreateNewVersionComponent implements OnInit, OnDestroy {
  @ViewChild('createVersionForm') createForm: NgForm;
  newBinaryForm: FormGroup;

  NEW_TAG_STR = '**新分支**';
  // inputs
  latestVersions: Version[];
  latestVersion: Version;
  acceptFileType: string;
  parent: string;
  categoryId: string;
  tag: string;
  tags: string[];

  // locals
  newVersion: Version;
  updateType: string = 'minor';

  file: globalThis.File;
  tmpUrl: string = undefined;

  selectSireVersion: string;
  convertedSireVersion: string;

  upload: Upload | undefined;
  uploadSub: Subscription;
  startTime: any;
  endTime: any;
  currTime: any;
  prevTime: any;
  speed: number = 0;
  bytesReceied: number = 0;
  oldbytes: number = 0;
  unit: string = "Mbps";
  SPEED_UPDATE_DELTA_RATE = 0.2;

  autoCreateChecked = false;
  useAwsS3 = true;
  formSubmitted = false;
  publishing = false;
  publishError = '';

  @HostListener('window:keyup.esc') onKeyUp() {
    this.requestCancel();
  }

  @HostListener('window:beforeunload', ['$event']) unloadHandler(event: Event) {
    event.returnValue = false;
  }

  get uploadProgressValue(): number {
    return Math.max(0, Math.min(100, this.upload?.progress ?? 0));
  }

  get uploadProgressPercent(): string {
    return `${this.uploadProgressValue.toFixed(0)}%`;
  }

  get uploadStatusText(): string {
    if (!this.upload) {
      return '等待上传';
    }

    if (this.upload.state === 'DONE') {
      return '上传完成';
    }

    if (this.upload.state === 'PENDING') {
      return '准备上传';
    }

    return '正在上传';
  }

  get uploadSizeText(): string {
    if (!this.upload) {
      return this.file ? this.formatBytes(this.file.size) : '未选择文件';
    }

    if (this.upload.total > 0) {
      return `${this.formatBytes(this.upload.loaded)} / ${this.formatBytes(this.upload.total)}`;
    }

    return this.file ? this.formatBytes(this.file.size) : '计算文件大小中';
  }

  get missingPublishRequirements(): string[] {
    const missing: string[] = [];
    if (!this.newBinaryForm?.get('desc')?.value) {
      missing.push('更新日志');
    }

    const cloudDiskFileUrl = this.newBinaryForm?.get('cloudDiskFileUrl')?.value;
    const fileUploaded = this.newBinaryForm?.get('fileUploaded')?.value;
    if (cloudDiskFileUrl === '' && fileUploaded === false) {
      missing.push('下载方式');
    }

    if (cloudDiskFileUrl !== '' && !isValidUrl(cloudDiskFileUrl)) {
      missing.push('有效的网盘链接');
    }

    return missing;
  }

  get publishStatusText(): string {
    if (this.publishing) return '正在发布…';
    if (this.publishError) return this.publishError;
    const missing = this.missingPublishRequirements;
    if (missing.length === 0) {
      return '已准备好发布';
    }

    return `发布前还需要：${missing.join('、')}`;
  }


  constructor(
    @Inject(MAT_DIALOG_DATA) public data: VersionData,
    private dialog: MatDialog,
    private san11PkService: San11PlatformServiceService,
    private notificationService: NotificationService,
    private interactionService: InteractionService,
    public dialogRef: MatDialogRef<CreateNewVersionComponent>,
    public uploadService: UploadService,
    private fb: FormBuilder,
    public editorService: EditorService,
    private progressService: ProgressService,
  ) {
    this.latestVersions = data.latestVersions;
    this.acceptFileType = data.acceptFileType;
    this.parent = data.parent;
    this.categoryId = data.categoryId;
    this.tags = data.tags;
    this.tag = data.tag;
    if (this.categoryId != '1') {
      this.tags.push(this.NEW_TAG_STR);
    }
    this.latestVersion = this.getLatestVersion(data.tag);

    if (this.isFirstTimeUpload(this.latestVersion)) {
      this.updateType = 'custom';
    } else {
      this.updateType = 'minor';
    }

    this.editorService.configEditor(false, undefined);

    this.newBinaryForm = this.fb.group({
      desc: ['', Validators.required],
      cloudDiskFileUrl: [''],
      cloudDiskFileCode: [''],
      fileUploaded: [false] // Dummy form control for file validation
    }, { validators: this.validateNewBinaryForm() });

  }

  validateNewBinaryForm(): ValidatorFn {
    return (formGroup: FormGroup): ValidationErrors | null => {
      if (!formGroup.get('desc').value) {
        return { 'descMissing': true };
      }

      const cloudDiskFileUrl = formGroup.get('cloudDiskFileUrl').value;
      const fileUploaded = formGroup.get('fileUploaded').value;
      if (cloudDiskFileUrl === '' && fileUploaded === false) {
        return { 'fileMissing': true };
      }

      if (cloudDiskFileUrl != '' && !isValidUrl(cloudDiskFileUrl)) {
        return { 'invalidUrl': true };
      }

      return null;
    };
  }

  ngOnInit(): void {
    this.dialogRef.disableClose = true;
    this.dialogRef.backdropClick().subscribe((_) => {
      this.requestCancel();
    });

    this.onVersionSelectorUpdate(this.updateType);
  }

  get showExperimentalRegion() {
    return isAdmin();
  }

  onDescEditorChange(event) {
    if (!this.newBinaryForm.get('desc').value) {
      this.autoCreateChecked = false;
    }
    this.newBinaryForm?.updateValueAndValidity();
  }

  onVersionSelectorUpdate(updateTypeValue) {
    this.updateType = updateTypeValue;

    if (updateTypeValue === 'major') {
      this.newVersion = new Version({
        major: increment(this.latestVersion.major),
        minor: "0",
        patch: "0"
      });
    } else if (updateTypeValue === 'minor') {
      this.newVersion = new Version({
        major: this.latestVersion.major,
        minor: increment(this.latestVersion.minor),
        patch: "0"
      });
    } else if (updateTypeValue === 'patch') {
      this.newVersion = new Version({
        major: this.latestVersion.major,
        minor: this.latestVersion.minor === '-1' ? '0' : this.latestVersion.minor,
        patch: increment(this.latestVersion.patch)
      });
    } else {
      this.newVersion = new Version({
        major: this.latestVersion.major,
        minor: increment(this.latestVersion.minor),
        patch: "0"
      });
    }
  }

  ngOnDestroy(): void {
    this.uploadSub?.unsubscribe();
  }

  @ViewChild('fileInput') fileInputElement: ElementRef
  selectFile(files: FileList | null): void {
    this.uploadSub?.unsubscribe();
    this.invalidateUpload();
    this.file = undefined;
    const file = files?.[0];

    if (file === undefined) {
      return;
    } else if (file.size > GlobalConstants.maxBinarySize) {
      this.notificationService.warn(`上传文件不能超过 ${GlobalConstants.maxBinarySize / 1024 / 1024}MB`);
      this.fileInputElement.nativeElement.value = '';
      return;
    } else {
      this.file = file;
    }

    if (this.categoryId === '1') {
      const re = /(?:\.([^.]+))?$/;
      const ext = re.exec(file.name)[1];
      if (ext === 'scp') {
        this.selectSireVersion = '2';
        this.convertedSireVersion = '1'
      } else {
        this.selectSireVersion = '1';
        this.convertedSireVersion = '2';
      }
    }
    this.uploadTmpFile();
  }

  private invalidateUpload(): void {
    // CreateBinary can move or delete the temporary object before returning an error.
    this.tmpUrl = undefined;
    this.upload = undefined;
    this.newBinaryForm.get('fileUploaded').setValue(false);
  }

  uploadTmpFile(): void {
    this.upload = {
      state: 'PENDING',
      progress: 0,
      loaded: 0,
      total: 0
    };
    const filename = `${this.parent}/binaries/${uuid()}`;
    this.tmpUrl = filename;
    this.prevTime = new Date().getTime();
    this.oldbytes = 0;
    // Network-link and GCS publications never need the AWS client.
    const file = this.file;
    const transfer = this.useAwsS3
      ? from(import('aws-sdk/clients/s3')).pipe(
          switchMap(({ default: S3 }) => this.uploadToS3(S3, file, filename)),
        )
      : this.uploadService.upload(file, GlobalConstants.tmpBucket, filename);

    this.uploadSub = transfer.subscribe({
      next: upload => {
        this.updateProgress(upload);
        if (upload.state === 'DONE') {
          this.newBinaryForm.get('fileUploaded').setValue(true);
        }
      },
      error: () => {
        this.invalidateUpload();
        this.fileInputElement.nativeElement.value = '';
        this.notificationService.warn('上传失败，请重新上传或选择其他文件。');
      },
    });
  }

  private uploadToS3(
    S3: typeof import('aws-sdk/clients/s3'),
    file: globalThis.File,
    filename: string,
  ): Observable<Upload> {
    return new Observable<Upload>(subscriber => {
      const bucket = new S3(
        {
          region: 'ap-east-1',
          // An anonymous user without any privilege.
          accessKeyId: 'AKIAY2GXL5CGRVMXA4VS',
          secretAccessKey: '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',
        }
      );
      const params = {
        Bucket: GlobalConstants.tmpBucket,
        Key: filename,
        Body: file,
        ContentType: file.type,
      };
      const transfer = bucket.upload(params);
      transfer.on('httpUploadProgress', ({ loaded, total }) => {
        subscriber.next({
          state: 'IN_PROGRESS',
          progress: loaded * 100 / (total || file.size || 1),
          loaded,
          total: total || file.size,
        });
      });
      let finished = false;
      transfer.send(error => {
        finished = true;
        if (error) {
          subscriber.error(error);
          return;
        }
        subscriber.next({ state: 'DONE', progress: 100, loaded: file.size, total: file.size });
        subscriber.complete();
      });
      return () => {
        if (!finished) transfer.abort();
      };
    });
  }

  updateProgress(upload: Upload) {
    this.upload = upload;
    this.bytesReceied = upload.loaded / 1000000;
    this.currTime = new Date().getTime();
    this.speed =
      (this.bytesReceied - this.oldbytes) /
      ((this.currTime - this.prevTime) / 1000);

    let speed =
      (this.bytesReceied - this.oldbytes) /
      ((this.currTime - this.prevTime) / 1000); // mb/second
    if (speed < 1) {
      this.unit = "KB/S";
      speed *= 1000;
    } else this.unit = "MB/S";

    if (Math.abs(this.speed - speed) / Math.max(this.speed, 1) > this.SPEED_UPDATE_DELTA_RATE) {
      this.speed = speed;
    }

    this.prevTime = this.currTime;
    this.oldbytes = this.bytesReceied;
  }

  private formatBytes(bytes: number): string {
    if (!Number.isFinite(bytes) || bytes <= 0) {
      return '0 B';
    }

    const units = ['B', 'KB', 'MB', 'GB'];
    let value = bytes;
    let unitIndex = 0;
    while (value >= 1024 && unitIndex < units.length - 1) {
      value /= 1024;
      unitIndex++;
    }

    const precision = value >= 10 || unitIndex === 0 ? 0 : 1;
    return `${value.toFixed(precision)} ${units[unitIndex]}`;
  }


  onNewBinaryFormSubmit() {
    if (this.publishing) return;
    this.formSubmitted = true;
    this.newBinaryForm.markAllAsTouched();
    this.newBinaryForm.updateValueAndValidity();
    if (this.newBinaryForm.invalid) {
      return;
    }
    let binary: Binary = new Binary({
      version: this.newVersion,
      description: this.newBinaryForm.value.desc,
      tag: this.tag,
    });

    if (this.newBinaryForm.value.cloudDiskFileUrl !== '') {
      binary.cloudDiskFile = new CloudDiskFile({
        url: this.newBinaryForm.value.cloudDiskFileUrl,
        code: this.newBinaryForm.value.cloudDiskFileCode,
      });
    } else {
      // Pattern for a tailing substring which start with `.` and does not contain `.` after the first char.
      const re = /(?:(\.[^.]+))?$/;
      const ext = re.exec(this.file.name)[1];
      binary.file = new File({
        // filename is OUTPUT_ONLY
        ext: ext,
        uri: this.tmpUrl,
        server: this.useAwsS3 ? File.Server.AWS_S3 : File.Server.GCS,
      });
    }

    const request = new CreateBinaryRequest({
      parent: this.parent,
      binary: binary,
    });

    this.publishError = '';
    this.publishing = true;
    this.progressService.loading();
    this.san11PkService.createBinary(request)
      .pipe(
        timeout({ first: 60000 }),
        throwIfEmpty(),
        finalize(() => this.progressService.complete()),
      )
      .subscribe({
        next: (resp: Binary) => {
          this.notificationService.success('创建成功');
          this.onClose();
        },
        error: (err) => {
          this.publishing = false;
          if (binary.file) this.invalidateUpload();

          // Only show a definitive rejection for explicit gRPC client errors.
          // A lost response can mean the version already exists. Never retry automatically.
          const rejected = [3, 5, 6, 7, 8, 9, 11, 16].includes(err?.statusCode);
          this.publishError = rejected
            ? `发布失败，${err.statusMessage || '请检查版本信息后重试'}`
            : '未能确认发布结果，请先在新标签页核对版本，避免重复发布。';
        }
      });
  }

  newTagSelected(tag: string) {
    if (tag === this.NEW_TAG_STR) {
      this.dialog.open(TextInputDialogComponent, {
        data: {
          title: '创建新分支',
          preSetText: ''
        }
      }).afterClosed().subscribe(
        data => {
          if (data) {
            this.tags.splice(this.tags.length - 1, 1);
            this.tags.push(data.data);
            this.tag = this.tags[this.tags.length - 1];


            this.latestVersions[this.tag] = new Version({ major: "1", minor: "-1", patch: "0" });

            this.latestVersion = this.getLatestVersion(this.tag);
            this.onVersionSelectorUpdate('custom');
          } else {
            this.tag = this.tags[0];
          }
        }
      );
    } else {
      this.latestVersion = this.getLatestVersion(this.tag);
      this.onVersionSelectorUpdate('minor');
    }
  }

  onCancel() {
    this.requestCancel();
  }

  private requestCancel(): void {
    if (this.publishing) return;
    this.interactionService.confirm({
      title: this.upload && this.upload.state !== 'DONE' ? '取消上传并退出？' : '放弃本次发布？',
      message: '尚未发布的版本信息和上传进度将不会保留。',
      confirmText: '放弃并退出',
      danger: true,
    }).subscribe(confirmed => {
      if (!confirmed) return;
      this.uploadSub?.unsubscribe();
      this.dialogRef.close();
    });
  }

  onClose() {
    this.dialogRef.close({ data: 'updated' });
  }

  updateMajor(input) {
    const pendingVersoin = new Version({ major: input.value, minor: this.newVersion.minor, patch: this.newVersion.patch });
    if (!this.validateVersion(pendingVersoin)) {
      this.notificationService.warn("版本号不合法: 新的版本号必须大于最新的已发布版本");
      input.value = this.newVersion.major;
      return;
    }
    this.newVersion = pendingVersoin;
  }
  updateMinor(input) {
    const pendingVersoin = new Version({ major: this.newVersion.major, minor: input.value, patch: this.newVersion.patch });
    if (!this.validateVersion(pendingVersoin)) {
      this.notificationService.warn("版本号不合法: 新的版本号必须大于最新的已发布版本");
      input.value = this.newVersion.minor;
      return;
    }
    this.newVersion = pendingVersoin;
  }
  updatePatch(input) {
    const pendingVersoin = new Version({ major: this.newVersion.major, minor: this.newVersion.minor, patch: input.value });
    if (!this.validateVersion(pendingVersoin)) {
      this.notificationService.warn("版本号不合法: 新的版本号必须大于最新的已发布版本");
      input.value = this.newVersion.patch;
      return;
    }
    this.newVersion = pendingVersoin;
  }

  validateVersion(version: Version) {
    if (isNaN(Number(version.major)) || isNaN(Number(version.minor)) || isNaN(Number(version.patch))) {
      console.debug("version is not a number: ${version}");
      return false;
    }
    if (Number(version.major) < 1 || Number(version.minor) < 0 || Number(version.patch) < 0) {
      return false;
    }
    return [version.major, version.minor, version.patch] > [this.latestVersion.major, this.latestVersion.minor, this.latestVersion.patch];
  }

  isFirstTimeUpload(version: Version): boolean {
    if (version.major === '1' && version.minor === '-1' && version.patch === '0') {
      return true;
    } else {
      return false;
    }
  }

  toggleAutoCreate(event) {
    this.autoCreateChecked = event.checked;

    if (this.autoCreateChecked) {
      if (this.editorService.getData() === '') {
        this.notificationService.warn('请输入 更新日志');
        setTimeout(() => {
          this.autoCreateChecked = false;
        });
      }
    }
  }

  onUseAwsS3Toggled(event) {
    this.useAwsS3 = event.checked;
  }

  getLatestVersion(tag: string) {
    if (this.latestVersions[tag] === null) {
      this.latestVersions[tag] = new Version({ major: "1", minor: "-1", patch: "0" });
    }
    return this.latestVersions[tag];
  }
}
