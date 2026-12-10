# Домашняя работа, Разработка информационных систем

Выполнил студент группы РИМ-160921к Тюрин Святослав Олегович

# Микросервисы ToDo и Short URL (FastAPI + SQLite + Docker)

Два независимых FastAPI-приложения. Каждый хранит данные в SQLite в директории
`/app/data`, которая при запуске контейнера подключается как именованный
Docker-том, поэтому данные переживают перезапуск и пересоздание контейнеров.
Автодокументация каждого сервиса доступна по адресу `/docs`.


## API

### ToDo-сервис (порт 8000)

| Метод  | Путь             | Описание                                             | Ответ            |
|--------|------------------|------------------------------------------------------|------------------|
| POST   | `/items`         | Создать задачу (`title`, `description?`, `completed=false`) | 201 + задача |
| GET    | `/items`         | Список всех задач                                    | 200 + список     |
| GET    | `/items/{id}`    | Задача по ID                                         | 200 / 404        |
| PUT    | `/items/{id}`    | Обновить задачу (обновляются только переданные поля) | 200 / 404        |
| DELETE | `/items/{id}`    | Удалить задачу                                       | 204 / 404        |

Таблица `items` создаётся автоматически при старте (`CREATE TABLE IF NOT EXISTS`).
Файл БД: `/app/data/todo.db`.

### Short URL-сервис (порт 8001)

| Метод | Путь               | Описание                                                        | Ответ        |
|-------|--------------------|-----------------------------------------------------------------|--------------|
| POST  | `/shorten`         | Принимает `{"url": "..."}`, возвращает `short_id` и короткую ссылку | 201 + JSON |
| GET   | `/{short_id}`      | Редирект (307) на полный URL, увеличивает счётчик переходов      | 307 / 404    |
| GET   | `/stats/{short_id}`| JSON с полным URL, датой создания и числом переходов             | 200 / 404    |

`GET /stats/{short_id}?download=true` отдаёт тот же JSON как скачиваемый файл
(`Content-Disposition: attachment`). Таблица `urls` создаётся автоматически при
старте. Файл БД: `/app/data/shorturl.db`.

## Запуск в Docker 

### 1. Создать именованные тома

```bash
docker volume create todo_data
docker volume create shorturl_data
```

### 2. Собрать образы

```bash
docker build -t todo-service ./todo_service
docker build -t shorturl-service ./shorturl_service
```

### 3. Запустить контейнеры

```bash
docker run -d --name todo     -p 8000:80 -v todo_data:/app/data     todo-service
docker run -d --name shorturl -p 8001:80 -v shorturl_data:/app/data shorturl-service
```

Каждый Dockerfile устанавливает зависимости (`pip install -r requirements.txt`),
копирует код, объявляет `VOLUME /app/data` и запускает Uvicorn на порту 80
(`uvicorn main:app --host 0.0.0.0 --port 80`).

Результат выполнения:

![Сборка тома 1_Short URL-сервис](src/img/1_build_shorturl-service.jpg)

![Сборка тома 2_ToDo-сервис](src/img/2_build_todo-service.jpg)


![Выполнение dokcer ps](src/img/3_ps.jpg)

## Проверка работоспособности

Проверка работоспособности сервисов проводилась в терминале VS Code. Синтаксис Powershell.

### ToDo-сервис

```Powershell
# Создать задачу
curl -i -X POST http://localhost:8000/items 
     -H "Content-Type: application/json" 
     -d '{"title": "Купить хлеб]", "description": "2 булки"}'




# Список задач
curl http://localhost:8000/items

# Задача по ID
curl http://localhost:8000/items/1

# Обновить (отметить выполненной)
curl -X PUT http://localhost:8000/items/1 
     -H "Content-Type: application/json" 
     -d '{"completed": true}'

# Удалить
curl -i -X DELETE http://localhost:8000/items/1   
```

Результат выполнения:

![Создание задачи](src/img/4_craete_task.jpg)

![Список задач](src/img/5_task_list.jpg)

### Short URL-сервис

```Powershell
# Создать короткую ссылку
curl -i -X POST http://localhost:8001/shorten \
     -H "Content-Type: application/json" \
     -d '{"url": "https://example.com/very/long/path?with=params"}'


# Редирект (подставьте свой short_id)
curl -i http://localhost:8001/<Короткая ссылка>        # полный URL
curl -L http://localhost:8001/<Короткая ссылка>        # перейти по ссылке

# Информация о ссылке
curl http://localhost:8001/stats/Ab3xY9

```
Результат выполнения:

![Создание ссылки](src/img/6_post_url.jpg)

![Инфо о ссылке](src/img/7_url_info.jpg)




### Проверка сохранности данных после перезапуска

Данные не пропадают, потому что файлы базы данных `todo.db` и `shorturl.db` лежат в
именованных томах `todo_data` и `shorturl_data`, а не в слое контейнера.

```bash
docker restart todo shorturl
curl http://localhost:8000/items
curl http://localhost:8001/stats/<short_id>
```

Результат проверки сохранности:
![Рестарт контейнера](src/img/8_rebut_chek.jpg)






## Переменные окружения

| Переменная | Сервис    | По умолчанию | Назначение                                        |
|------------|-----------|--------------|---------------------------------------------------|
| `DATA_DIR` | оба       | `data` (в образе — `/app/data`) | Директория файла SQLite (точка монтирования тома) |
| `BASE_URL` | Short URL | адрес из запроса | Внешний базовый адрес для построения короткой ссылки (например, за прокси) |
