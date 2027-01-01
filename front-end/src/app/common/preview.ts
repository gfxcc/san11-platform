import { environment } from 'src/environments/environment';

// Only the dedicated UI review build shares the public catalog with production.
export const isPreview = 'catalogPreview' in environment && environment.catalogPreview === true;
