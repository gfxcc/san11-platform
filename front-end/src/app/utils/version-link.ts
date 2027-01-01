import { isPreview } from '../common/preview';
// A binary ID is stable across new uploads, sorting and identical labels in other branches.
export function versionLink(packageName: string, binaryName: string): string {
  const match = /^(categories\/[1-9]\d*\/packages\/[1-9]\d*)\/binaries\/([1-9]\d*)$/.exec(binaryName);
  if (!match || match[1] !== packageName) throw new Error('Invalid package version');
  return new URL((isPreview ? '/#/' : '/') + packageName + '?version=' + match[2], window.location.origin).href;
}

export async function copyShareLink(url: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(url);
    return true;
  } catch {
    // Clipboard may be disabled in embedded browsers and private windows.
    window.prompt('请手动复制以下链接', url);
    return false;
  }
}
