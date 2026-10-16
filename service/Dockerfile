FROM golang:1.27-alpine AS builder

WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download

COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /bin/demo-service .

FROM alpine:3.24

# hadolint ignore=DL3018
RUN apk --no-cache add ca-certificates curl tzdata

WORKDIR /app
COPY --from=builder /bin/demo-service /app/demo-service

EXPOSE 8080 8081

ENTRYPOINT ["/app/demo-service"]
