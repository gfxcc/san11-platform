package contract

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/grpc-ecosystem/grpc-gateway/v2/runtime"
	gw "main/gen/go"
)

const downloadURL = "https://example.invalid/test.7z"

type publicCatalog struct {
	gw.UnimplementedSan11PlatformServer
}

func (publicCatalog) ListPackages(_ context.Context, req *gw.ListPackagesRequest) (*gw.ListPackagesResponse, error) {
	return &gw.ListPackagesResponse{
		Packages: []*gw.Package{{Name: req.Parent + "/packages/118", PackageName: "test"}},
	}, nil
}

func (publicCatalog) ListBinaries(_ context.Context, req *gw.ListBinariesRequest) (*gw.ListBinariesResponse, error) {
	return &gw.ListBinariesResponse{
		Binaries: []*gw.Binary{{Name: req.Parent + "/binaries/219"}},
	}, nil
}

func (publicCatalog) DownloadBinary(_ context.Context, req *gw.DownloadBinaryRequest) (*gw.Binary, error) {
	return &gw.Binary{
		Name:     req.Name,
		Resource: &gw.Binary_File{File: &gw.File{Url: downloadURL}},
	}, nil
}

// Exercise the paths from playbook/gateway-usage.md as a native client would,
// without an Origin, session, custom headers or POST body. Use plain JSON to
// catch wire format changes that a generated client could silently absorb.
func TestAnonymousGateway(t *testing.T) {
	mux := runtime.NewServeMux()
	if err := gw.RegisterSan11PlatformHandlerServer(context.Background(), mux, publicCatalog{}); err != nil {
		t.Fatal(err)
	}
	request := func(method, path string, result any) {
		t.Helper()
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, httptest.NewRequest(method, path, nil))
		if w.Code != http.StatusOK {
			t.Fatalf("%s %s returned %d", method, path, w.Code)
		}
		if err := json.Unmarshal(w.Body.Bytes(), result); err != nil {
			t.Fatal(err)
		}
	}

	var catalog struct {
		Packages []struct{ Name, PackageName string }
	}
	request(http.MethodGet, "/v1/categories/4/packages", &catalog)
	if len(catalog.Packages) != 1 || catalog.Packages[0].Name != "categories/4/packages/118" || catalog.Packages[0].PackageName != "test" {
		t.Fatal("unexpected package listing")
	}

	const binary = "categories/2/packages/120/binaries/219"
	var versions struct {
		Binaries []struct{ Name string }
	}
	request(http.MethodGet, "/v1/categories/2/packages/120/binaries", &versions)
	if len(versions.Binaries) != 1 || versions.Binaries[0].Name != binary {
		t.Fatal("unexpected binary listing")
	}

	var download struct {
		Name string
		File struct{ URL string }
	}
	request(http.MethodPost, "/v1/"+binary+":download", &download)
	if download.Name != binary || download.File.URL != downloadURL {
		t.Fatal("download must return the requested binary and file.url")
	}
}
