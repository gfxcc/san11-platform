FROM golang:1.21.3

WORKDIR /app

COPY go.mod go.sum ./
RUN go mod download

COPY ./main.go /app/main.go
COPY ./gen /app/gen
COPY ./traffic /app/traffic

RUN go build -mod=readonly -o /usr/local/bin/san11-gateway main.go
