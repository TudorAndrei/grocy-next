<?php

// Supply the application connection to the unchanged Grocy services.
trait NativeListContext
{
    public function __construct(private NativeDatabase $database)
    {
    }

    protected function getDatabase()
    {
        if (defined('NATIVE_HTTP_CONTEXT')) return $this->getDatabaseService()->GetDbConnection();
        return $this->database;
    }

    protected function getDatabaseService()
    {
        if (defined('NATIVE_HTTP_CONTEXT')) return Grocy\Services\DatabaseService::getInstance();
        return new NativeReadDatabaseService($this->database);
    }

    protected function getUsersService()
    {
        return new NativeUsersService($this->database);
    }

    protected function getApiKeyService()
    {
        return new NativeApiKeyService($this->database);
    }

    protected function getFilesService()
    {
        return new NativeFilesService(NATIVE_FILES_ROOT);
    }

    protected function getApplicationService()
    {
        return new NativeApplicationService($this->database);
    }

    protected function getPrintService()
    {
        return new NativePrintService($this->database);
    }

    protected function getCalendarService()
    {
        return new NativeCalendarService($this->database);
    }

    protected function getTasksService()
    {
        return new NativeTasksService($this->database);
    }

    protected function getChoresService()
    {
        return new NativeChoresService($this->database);
    }

    protected function getBatteriesService()
    {
        return new NativeBatteriesService($this->database);
    }

    protected function getStockService()
    {
        return new NativeStockService($this->database);
    }

    protected function getRecipesService()
    {
        return new NativeRecipesService($this->database);
    }
}

trait NativeUrlContext
{
    use NativeListContext { __construct as private setDatabase; }

    public function __construct(NativeDatabase $database)
    {
        $this->setDatabase($database);
        $this->AppContainer = new class {
            public function get(string $name)
            {
                return match ($name) {
                    'UrlManager' => new Grocy\Helpers\UrlManager(GROCY_BASE_URL),
                    default => throw new RuntimeException('Unknown native calendar dependency'),
                };
            }
        };
    }
}
