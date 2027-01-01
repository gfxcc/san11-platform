import { decodePack, encodePack, ModPack } from './pack.model';

describe('MOD pack snapshots', () => {
  const original: ModPack = {
    id: 'local-only', title: '内政 🐴', description: '先安装前置插件',
    items: [
      {packageName: 'categories/1/packages/37', title: '插件', branch: 'SIRE 1', binaryId: '9', version: 'v1-2-0'},
      {packageName: 'categories/3/packages/2', title: '剧本', branch: '默认', binaryId: '10', version: 'v2-0-0'},
    ],
  };
  it('preserves ordering, Unicode, branch and version IDs without the local ID', () => {
    const token = encodePack(original);
    expect(token).toMatch(/^[A-Za-z0-9_-]+$/);
    expect(decodePack(token)).toEqual({...original, id: ''});
    const copy = decodePack(token);
    copy.items.pop();
    expect(decodePack(token).items.length).toBe(2);
  });
  it('rejects missing, oversized, truncated or unexpected data', () => {
    expect(decodePack('a'.repeat(12001))).toBeNull();
    expect(decodePack('not-a-pack')).toBeNull();
    expect(decodePack(encodePack(original).slice(0, -5))).toBeNull();
    expect(decodePack(btoa('[1,"title","",[]]'))).toBeNull();
    expect(decodePack(btoa('[1,"title","",[[1,2,3,4,5,6]]]'))).toBeNull();
  });
  it('rejects duplicate resources, arbitrary paths and nonnumeric IDs', () => {
    const item = original.items[0];
    expect(encodePack({...original, items: [item, item]})).toBeNull();
    expect(encodePack({...original, items: [{...item, binaryId: '1&sid=x'}]})).toBeNull();
    expect(encodePack({...original, items: [{...item, packageName: '//outside'}]})).toBeNull();
    expect(decodePack(btoa('[1,"a","",[["1","../2","1","x","y","v1-1-1"]]]'))).toBeNull();
  });
});
