-- PostgreSQL veritabanı ve kullanıcı oluşturma
-- Çalıştırma:  sudo -u postgres psql -f deploy/postgresql_kurulum.sql
-- Not: şifreyi değiştirip aynı değeri .env içindeki DB_PASSWORD alanına yazın.

CREATE USER uzmanbul WITH PASSWORD 'DEGISTIR';
-- Türkçe sıralama/büyük-küçük harf için tr_TR.UTF-8 yerelinin sistemde kurulu olması gerekir:
--   sudo locale-gen tr_TR.UTF-8   (Debian/Ubuntu)
CREATE DATABASE uzmanbul
    OWNER uzmanbul
    ENCODING 'UTF8'
    LC_COLLATE 'tr_TR.UTF-8'
    LC_CTYPE 'tr_TR.UTF-8'
    TEMPLATE template0;

\c uzmanbul
GRANT ALL ON SCHEMA public TO uzmanbul;
