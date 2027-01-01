import { Component, EventEmitter, inject, Input, OnChanges, Output, SimpleChanges } from "@angular/core";
import { MatDialog } from "@angular/material/dialog";
import { PackService } from 'src/app/packs/pack.service';
import { isPreview } from 'src/app/common/preview';
import { copyShareLink, versionLink } from 'src/app/utils/version-link';
import { saveAs } from 'file-saver';
import { TextDialogComponent } from "src/app/common/components/text-dialog/text-dialog.component";
import { NotificationService } from "src/app/common/notification.service";
import { InteractionService } from "src/app/common/interaction.service";
import { DownloadService } from "src/app/service/download.service";
import { San11PlatformServiceService } from "src/app/service/san11-platform-service.service";
import { version2str } from "src/app/utils/binary_util";
import { Binary, DeleteBinaryRequest, DownloadBinaryRequest, FieldMask, Package, UpdateBinaryRequest } from "src/proto/san11-platform.pb";


export interface Branch {
    name: string;
    binaries: Binary[];
    disabled: boolean;
}
@Component({
    selector: 'branch',
    templateUrl: './branch.html',
    styleUrls: ['./branch.css']
})
export class BranchComponent implements OnChanges {
    @Input() package: Package;
    @Input() branch: Branch;
    @Input() linkedBinary?: Binary;
    @Input() editorPermission: boolean;
    @Input() descriptionEditable: boolean;
    @Output() updateDownloadProgress = new EventEmitter();
    @Output() downloadEvent = new EventEmitter<Binary>();
    @Output() reload = new EventEmitter();
    readonly packService = inject(PackService);
    readonly isPreview = isPreview;
    readonly pageSize = 5;
    pageIndex = 0;
    historicalBinaries: Binary[] = [];
    visibleBinaries: Binary[] = [];

    displayedColumns: string[] = ['version', 'createTime', 'size', 'downloadCount', 'actions'];

    startTime: any;
    endTime: any;
    currTime: any;
    prevTime: any;
    SPEED_UPDATE_DELTA_RATE = 0.2;
    bytesReceied: number = 0;
    oldbytes: number = 0;
    unit: string = "Mbps";
    speed: number = 0;

    constructor(
        private dialog: MatDialog,
        private san11pkService: San11PlatformServiceService,
        private notificationService: NotificationService,
        private interactionService: InteractionService,
        private downloads: DownloadService,
    ) {
    }

    ngOnChanges(changes: SimpleChanges): void {
        if (!changes.branch && !changes.linkedBinary) return;
        this.historicalBinaries = this.branch.binaries.slice(1);
        const index = this.historicalBinaries.indexOf(this.linkedBinary);
        this.showPage(index < 0 ? 0 : Math.floor(index / this.pageSize));
    }

    showPage(index: number): void {
        this.pageIndex = index;
        const start = index * this.pageSize;
        this.visibleBinaries = this.historicalBinaries.slice(start, start + this.pageSize);
    }

    async copyVersionLink(binary: Binary): Promise<void> {
        try {
            if (await copyShareLink(versionLink(this.package.name, binary.name))) {
                this.notificationService.success('已复制 ' + this.getVersionStr(binary) + ' 的版本链接');
            }
        } catch {
            this.notificationService.warn('无法复制版本链接，请刷新后重试');
        }
    }

    getVersionStr(binary: Binary): string {
        return version2str(binary.version);
    }

    get recommendedBinary(): Binary | undefined {
        return this.branch?.binaries?.[0];
    }

    get hasHistory(): boolean {
        return this.historicalBinaries.length > 0;
    }

    getDownloadLabel(binary: Binary): string {
        const recommended = binary === this.recommendedBinary;
        if (this.isPreview) return recommended ? '测试站不下载' : '仅预览';
        if (binary.file) return recommended ? '下载推荐版本' : '下载';
        if (binary.cloudDiskFile) return recommended ? '打开网盘下载' : '网盘下载';
        if (binary.downloadMethod) return recommended ? '查看下载方式' : '下载方式';
        return '查看版本';
    }

    getDownloadIcon(binary: Binary): string {
        if (this.isPreview) return 'visibility';
        if (binary?.cloudDiskFile) {
            return 'cloud_download';
        }
        if (binary?.downloadMethod) {
            return 'info';
        }
        return 'download';
    }


    onDescription(binary: Binary) {
        this.dialog.open(TextDialogComponent, {
            panelClass: 'app-responsive-dialog',
            data: {
                title: "更新日志",
                content: binary.description,
                editable: this.descriptionEditable,
            }
        }).afterClosed().subscribe(
            data => {
                if (this.descriptionEditable && data && data.data != binary.description) {
                    const request = new UpdateBinaryRequest({
                        binary: new Binary({
                            name: binary.name,
                            description: data.data,
                        }),
                        updateMask: new FieldMask({
                            paths: ['description']
                        })
                    });

                    this.san11pkService.updateBinary(request).subscribe(
                        binary => {
                            this.notificationService.success('更新成功');
                        },
                        error => {
                            this.notificationService.warn(`更新失败: ${error.statusMessage}`)
                        }
                    );
                }
            }
        );
    }

    onDownload(binary: Binary) {
        if (this.isPreview) return;
        this.san11pkService.downloadBinary(new DownloadBinaryRequest({
            name: binary.name
        })).subscribe({
            next: (binary: Binary) => {
                this.downloadEvent.emit(binary);
                if (binary.file) {
                    saveAs(binary.file.url, binary.file.filename);
                } else if (binary.downloadMethod) {
                    this.dialog.open(TextDialogComponent, {
                        panelClass: 'app-responsive-dialog',
                        data: {
                            title: '下载方式',
                            content: binary.downloadMethod
                        }
                    });
                } else if (binary.cloudDiskFile) {
                    window.open(binary.cloudDiskFile.url, '_blank');
                }
            },
            error: err => {
                this.notificationService.warn('下载失败' + err.statusMessage);
            }
        });
    }

    copyCloudDiskCode(binary: Binary): void {
        navigator.clipboard.writeText(binary.cloudDiskFile.code).then(() => {
            this.notificationService.success('网盘密码已复制');
        });
    }

    onDelete(binary: Binary) {
        this.interactionService.confirm({
            title: '删除版本',
            message: `确定要删除版本 ${version2str(binary.version)} 吗？此操作不可撤销。`,
            confirmText: '删除版本',
            danger: true,
        }).subscribe(confirmed => confirmed && this.san11pkService.deleteBinary(new DeleteBinaryRequest({
            name: binary.name
        })).subscribe(
            empty => {
                this.notificationService.success('删除成功');
                this.reload.emit();
            },
            error => {
                this.notificationService.warn('删除失败:' + error.statusMessage);
            }
        ));
    }

    onOffload(binary: Binary) {
        this.interactionService.confirm({
            title: '卸载版本文件',
            message: `将清除版本 ${version2str(binary.version)} 的文件，但保留版本记录。`,
            confirmText: '卸载文件',
            danger: true,
        }).subscribe(confirmed => confirmed && this.san11pkService.updateBinary(new UpdateBinaryRequest({
            binary: new Binary({
                name: binary.name,
            }),
            updateMask: new FieldMask({
                paths: ['file']
            })
        })).subscribe(
            resp => {
                this.notificationService.success('卸载成功');
                this.reload.emit();
            },
            error => {
                this.notificationService.warn('卸载失败:' + error.statusMessage);
            }
        ));
    }
}
