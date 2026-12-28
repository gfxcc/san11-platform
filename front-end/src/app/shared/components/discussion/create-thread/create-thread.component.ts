import { CommonModule } from '@angular/common';
import { AngularMaterialModule } from 'src/app/angular-material.module';
import { CKEditorModule } from '@ckeditor/ckeditor5-angular';
import { Component, HostListener, Inject, OnInit, Optional } from '@angular/core';
import { FormBuilder, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { Router } from '@angular/router';
import { NotificationService } from 'src/app/common/notification.service';
import { EditorService } from 'src/app/service/editor.service';
import { San11PlatformServiceService } from 'src/app/service/san11-platform-service.service';
import { CreateThreadRequest, Thread } from 'src/proto/san11-platform.pb';


export interface CreateThreadArgs {
  parent: string,
}
@Component({
  standalone: true,
  imports: [CommonModule, AngularMaterialModule, ReactiveFormsModule, CKEditorModule],
  providers: [EditorService],
  selector: 'app-create-thread',
  templateUrl: './create-thread.component.html',
  styleUrls: ['./create-thread.component.css']
})
export class CreateThreadComponent implements OnInit {
  createThreadForm: FormGroup;
  parent: string;

  createThreadLoading = false;

  constructor(
    @Optional() public dialogRef: MatDialogRef<CreateThreadComponent> | null,
    private notificationService: NotificationService,
    private router: Router,
    private formBuilder: FormBuilder,
    private san11pkService: San11PlatformServiceService,
    public editorService: EditorService,
    @Optional() @Inject(MAT_DIALOG_DATA) data: CreateThreadArgs | null,
  ) {
    // The /discussion/create route has no MatDialog injector.
    this.parent = data?.parent ?? 'discussion';
  }

  ngOnInit(): void {
    this.createThreadForm = this.formBuilder.group({
      subject: ['',
        [
          Validators.required,
          Validators.minLength(2),
          Validators.maxLength(32)
        ]],
    });

    this.editorService.configEditor(false, undefined);
  }

  @HostListener('document:keydown.meta.enter', ['$event'])
  onEnter(event: KeyboardEvent) {
    // check if cmd+enter is pressed
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
      if (this.createThreadForm.invalid) {
        return;
      }
      // trigger button click event
      this.onCreateThread();
    }
  }


  get subject() {
    return this.createThreadForm.get('subject');
  }
  get content() {
    return this.createThreadForm.get('content');
  }

  onCreateThread() {
    const content = this.editorService.getData();
    this.createThreadLoading = true;
    this.san11pkService.createThread(new CreateThreadRequest({
      parent: this.parent,
      thread: new Thread({
        subject: this.subject.value,
        content,
      })
    })).subscribe({
      next: (resp: Thread) => {
        this.createThreadLoading = false;
        this.router.navigate([resp.name]);
        this.dialogRef?.close({ data: content });
      },
      error: error => {
        this.createThreadLoading = false;
        this.notificationService.warn(`创建失败: ${error.statusMessage}.`);
      },
    });
  }
}
